"""
Central de suporte do OPERADOR (admin da plataforma): indicadores ao vivo, mapa, bugs do rastreador, IPs públicos,
chamados com a triagem do agente do SAC e a caixa de entrada do SAC. Não lê conteúdo de projeto: só vê o nome do
projeto de um chamado quando o cliente autorizou o acesso de suporte (ou enquanto OPERADOR_VE_CONTEUDO).
"""

from collections import Counter
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app import auditoria, sac, suporte
from app.config import settings
from app.database import get_db
from app.deps import IdPath, exigir_papel, salvar
from app.models import (
    AcessoSuporte,
    Bug,
    Chamado,
    Empresa,
    MensagemChamado,
    MensagemSac,
    Ocorrencia,
    PapelUsuario,
    Projeto,
    StatusChamado,
    Usuario,
)
from app.routers.suporte import chamado_read, pessoa_curta, resumo_chamado
from app.schemas_suporte import (
    AtualizarBug,
    AtualizarChamado,
    BugRead,
    BugResumo,
    ChamadoDoSac,
    ChamadoRead,
    ChamadoResumo,
    IpPublico,
    LeituraSac,
    LerMensagemSac,
    MensagemNova,
    MensagemSacRead,
    OcorrenciaRead,
    PedidoDeAcesso,
    PessoaCurta,
    PessoaOnline,
    PontoMapa,
    ResumoCentral,
)
from app.security import agora_utc

router = APIRouter(prefix="/central", tags=["Central de suporte"])
operador = exigir_papel(PapelUsuario.ADMIN)


@router.get("/resumo", response_model=ResumoCentral)
def resumo(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> dict:
    return suporte.resumo(db)


@router.get("/mapa", response_model=List[PontoMapa])
def mapa(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    return suporte.pontos_do_mapa(db)


@router.get("/pessoas-online", response_model=List[PessoaOnline])
def pessoas_online(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    return suporte.pessoas_online(db)


@router.get("/ips", response_model=List[IpPublico])
def ips(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    return suporte.ips_publicos(db)


@router.get("/ocorrencias", response_model=List[OcorrenciaRead])
def ocorrencias(abertas: bool = True, bug_id: Optional[int] = Query(None, ge=1), limite: int = Query(100, ge=1, le=500),
                db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> List[OcorrenciaRead]:
    consulta = select(Ocorrencia).options(selectinload(Ocorrencia.empresa))
    if abertas:
        consulta = consulta.where(Ocorrencia.resolvida_em.is_(None))
    if bug_id:
        consulta = consulta.where(Ocorrencia.bug_id == bug_id)
    return [suporte.ocorrencia_read(o) for o in db.scalars(consulta.order_by(Ocorrencia.id.desc()).limit(limite))]


@router.get("/empresas/{empresa_id}/pessoas", response_model=List[PessoaCurta])
def pessoas_da_empresa(empresa_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    """Para registrar um chamado do SAC em nome de alguém da empresa."""
    return [pessoa_curta(u) for u in db.scalars(select(Usuario).where(
        Usuario.empresa_id == empresa_id, Usuario.ativo.is_(True)).order_by(Usuario.nome))]


# ---------- Bugs (rastreador) ----------


def _empresas_por_bug(db: Session, ids: List[int]) -> dict:
    if not ids:
        return {}
    return dict(db.execute(select(Ocorrencia.bug_id, func.count(func.distinct(Ocorrencia.empresa_id)))
                           .where(Ocorrencia.bug_id.in_(ids)).group_by(Ocorrencia.bug_id)).all())


def _bug_resumo(bug: Bug, empresas: int) -> BugResumo:
    return BugResumo(id=bug.id, origem=bug.origem, tipo=bug.tipo, titulo=bug.titulo, onde=bug.onde, status=bug.status,
                     ocorrencias=bug.ocorrencias, empresas=empresas, primeira_vez=bug.primeira_vez,
                     ultima_vez=bug.ultima_vez, ultima_versao=bug.ultima_versao)


def ler_bug(db: Session, bug: Bug) -> BugRead:
    ocorrencias = list(db.scalars(select(Ocorrencia).where(Ocorrencia.bug_id == bug.id).order_by(Ocorrencia.id.desc()).limit(500)))

    def mais_comuns(valores: list) -> List[str]:
        return [f"{v} ({n}x)" for v, n in Counter(v for v in valores if v).most_common(8)]

    return BugRead(
        **_bug_resumo(bug, _empresas_por_bug(db, [bug.id]).get(bug.id, 0)).model_dump(),
        pilha=bug.pilha or [], nota=bug.nota, resolvido_em=bug.resolvido_em,
        rotas=mais_comuns([o.rota for o in ocorrencias]), navegadores=mais_comuns([o.navegador for o in ocorrencias]),
        versoes=mais_comuns([o.versao for o in ocorrencias]),
        cidades=mais_comuns([", ".join(x for x in (o.cidade, o.estado) if x) for o in ocorrencias]),
    )


@router.get("/bugs", response_model=List[BugResumo])
def bugs(situacao: str = Query("aberto", pattern="^(aberto|resolvido|ignorado|todos)$"), db: Session = Depends(get_db),
         _: Usuario = Depends(operador)) -> List[BugResumo]:
    consulta = select(Bug)
    if situacao != "todos":
        consulta = consulta.where(Bug.status == situacao)
    lista = list(db.scalars(consulta.order_by(Bug.ultima_vez.desc()).limit(300)))
    empresas = _empresas_por_bug(db, [b.id for b in lista])
    return [_bug_resumo(b, empresas.get(b.id, 0)) for b in lista]


@router.get("/bugs/{bug_id}", response_model=BugRead)
def ver_bug(bug_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> BugRead:
    bug = db.get(Bug, bug_id)
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug não encontrado.")
    return ler_bug(db, bug)


@router.patch("/bugs/{bug_id}", response_model=BugRead)
def atualizar_bug(bug_id: IdPath, payload: AtualizarBug, db: Session = Depends(get_db),
                  usuario: Usuario = Depends(operador)) -> BugRead:
    bug = db.get(Bug, bug_id)
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug não encontrado.")
    if payload.nota is not None:
        bug.nota = payload.nota.strip() or None
    if payload.status is not None and payload.status != bug.status:
        bug.status = payload.status
        bug.resolvido_em = agora_utc() if payload.status == "resolvido" else None
        if payload.status != "aberto":  # o mapa deixa de mostrar as ocorrências dele
            for o in db.scalars(select(Ocorrencia).where(Ocorrencia.bug_id == bug.id, Ocorrencia.resolvida_em.is_(None))):
                o.resolvida_em = agora_utc()
        auditoria.registrar(db, "bug.atualizado", "bug", bug.id, usuario=usuario, detalhes={"status": payload.status})
    salvar(db)
    return ler_bug(db, bug)


# ---------- Chamados ----------


def _carregar(db: Session, chamado_id: int) -> Chamado:
    chamado = db.scalar(select(Chamado).where(Chamado.id == chamado_id).options(
        selectinload(Chamado.mensagens).selectinload(MensagemChamado.autor),
        selectinload(Chamado.acessos).selectinload(AcessoSuporte.projeto),
        selectinload(Chamado.acessos).selectinload(AcessoSuporte.autorizado_por),
        selectinload(Chamado.empresa), selectinload(Chamado.aberto_por)))
    if chamado is None:
        raise HTTPException(status_code=404, detail="Chamado não encontrado.")
    return chamado


def _ler(db: Session, chamado: Chamado) -> ChamadoRead:
    agora = agora_utc()
    autorizado = any(suporte.situacao_acesso(a, agora) == "ativo" for a in chamado.acessos)
    leitura = chamado_read(chamado, mostrar_projeto=autorizado or settings.operador_ve_conteudo, pode_autorizar=False,
                           com_triagem=True)
    if leitura.projeto_nome is None and chamado.projeto_id and settings.operador_ve_conteudo:
        projeto = db.get(Projeto, chamado.projeto_id)
        leitura.projeto_nome = projeto.nome_projeto if projeto else None
    return leitura


@router.get("/chamados", response_model=List[ChamadoResumo])
def chamados(situacao: Optional[str] = Query(None, pattern="^(abertos|resolvidos|todos)$"),
             empresa_id: Optional[int] = Query(None, ge=1), db: Session = Depends(get_db),
             _: Usuario = Depends(operador)) -> List[ChamadoResumo]:
    consulta = select(Chamado).options(selectinload(Chamado.empresa), selectinload(Chamado.aberto_por),
                                       selectinload(Chamado.mensagens))
    if situacao in (None, "abertos"):
        consulta = consulta.where(Chamado.status != StatusChamado.RESOLVIDO)
    elif situacao == "resolvidos":
        consulta = consulta.where(Chamado.status == StatusChamado.RESOLVIDO)
    if empresa_id:
        consulta = consulta.where(Chamado.empresa_id == empresa_id)
    lista = list(db.scalars(consulta.order_by(Chamado.atualizado_em.desc()).limit(300)))
    ativos = suporte.chamados_com_acesso_ativo(db, (c.id for c in lista))
    gravidade = {"critica": 0, "alta": 1, "media": 2, "baixa": 3}
    lista.sort(key=lambda c: (c.status == StatusChamado.RESOLVIDO, gravidade[c.gravidade.value]))
    return [resumo_chamado(c, len(c.mensagens), c.id in ativos) for c in lista]


@router.post("/chamados", response_model=ChamadoRead, status_code=status.HTTP_201_CREATED)
def registrar_chamado(payload: ChamadoDoSac, tarefas: BackgroundTasks, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(operador)) -> ChamadoRead:
    """Chamado que chegou pelo SAC, e-mail ou telefone (ou da caixa de entrada do SAC)."""
    if db.get(Empresa, payload.empresa_id) is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    if payload.aberto_por_id is not None:
        pessoa = db.get(Usuario, payload.aberto_por_id)
        if pessoa is None or pessoa.empresa_id != payload.empresa_id:
            raise HTTPException(status_code=422, detail="Essa pessoa não é da empresa do chamado.")
    mensagem_sac = None
    if payload.mensagem_sac_id is not None:
        mensagem_sac = db.get(MensagemSac, payload.mensagem_sac_id)
        if mensagem_sac is None or mensagem_sac.chamado_id is not None:
            raise HTTPException(status_code=409, detail="Essa mensagem do SAC já virou chamado (ou não existe).")
    chamado = Chamado(empresa_id=payload.empresa_id, aberto_por_id=payload.aberto_por_id, registrado_por_id=usuario.id,
                      canal=payload.canal, titulo=payload.titulo, descricao=payload.descricao, gravidade=payload.gravidade)
    db.add(chamado)
    db.flush()
    if mensagem_sac is not None:
        mensagem_sac.chamado_id, mensagem_sac.empresa_id = chamado.id, payload.empresa_id
    auditoria.registrar(db, "chamado.registrado", "chamado", chamado.id, usuario=usuario, detalhes={"canal": payload.canal})
    salvar(db)
    tarefas.add_task(sac.triar_em_segundo_plano, chamado.id)
    return _ler(db, _carregar(db, chamado.id))


@router.get("/chamados/{chamado_id}", response_model=ChamadoRead)
def ver_chamado(chamado_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ChamadoRead:
    return _ler(db, _carregar(db, chamado_id))


@router.post("/chamados/{chamado_id}/triagem", response_model=ChamadoRead)
def refazer_triagem(chamado_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ChamadoRead:
    """O agente do SAC lê o chamado de novo (na hora)."""
    chamado = _carregar(db, chamado_id)
    chamado.triagem = sac.triar(db, chamado)
    salvar(db)
    return _ler(db, _carregar(db, chamado_id))


@router.patch("/chamados/{chamado_id}", response_model=ChamadoRead)
def atualizar_chamado(chamado_id: IdPath, payload: AtualizarChamado, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(operador)) -> ChamadoRead:
    chamado = _carregar(db, chamado_id)
    mudancas = payload.model_dump(exclude_unset=True, exclude_none=True)
    for campo, valor in mudancas.items():
        setattr(chamado, campo, valor)
    if payload.status is not None:
        chamado.resolvido_em = agora_utc() if payload.status == StatusChamado.RESOLVIDO else None
        if payload.status == StatusChamado.RESOLVIDO:  # resolvido: o acesso ao projeto termina junto
            for acesso in chamado.acessos:
                if acesso.encerrado_em is None:
                    acesso.encerrado_em, acesso.encerrado_por_id = agora_utc(), usuario.id
    chamado.atualizado_em = agora_utc()
    auditoria.registrar(db, "chamado.atualizado", "chamado", chamado.id, usuario=usuario,
                        detalhes={k: (v.value if hasattr(v, "value") else v) for k, v in mudancas.items()})
    salvar(db)
    return _ler(db, _carregar(db, chamado_id))


@router.post("/chamados/{chamado_id}/mensagens", response_model=ChamadoRead, status_code=status.HTTP_201_CREATED)
def responder(chamado_id: IdPath, payload: MensagemNova, db: Session = Depends(get_db),
              usuario: Usuario = Depends(operador)) -> ChamadoRead:
    chamado = _carregar(db, chamado_id)
    db.add(MensagemChamado(chamado_id=chamado.id, autor_id=usuario.id, do_suporte=True, texto=payload.texto))
    if chamado.status == StatusChamado.ABERTO:
        chamado.status = StatusChamado.EM_ATENDIMENTO
    chamado.atualizado_em = agora_utc()
    salvar(db)
    db.expire(chamado)
    return _ler(db, _carregar(db, chamado_id))


@router.post("/chamados/{chamado_id}/pedir-acesso", response_model=ChamadoRead, status_code=status.HTTP_201_CREATED)
def pedir_acesso(chamado_id: IdPath, payload: PedidoDeAcesso, db: Session = Depends(get_db),
                 usuario: Usuario = Depends(operador)) -> ChamadoRead:
    """Pede ao cliente para ver o projeto do chamado. Quem edita o projeto autoriza (ou não) no app."""
    chamado = _carregar(db, chamado_id)
    projeto_empresa = db.scalar(select(Projeto.empresa_id).where(Projeto.id == payload.projeto_id))
    if payload.projeto_id != chamado.projeto_id or projeto_empresa != chamado.empresa_id:
        raise HTTPException(status_code=422, detail="Só dá para pedir acesso ao projeto informado no chamado.")
    agora = agora_utc()
    if not any(a.projeto_id == payload.projeto_id and suporte.situacao_acesso(a, agora) in ("pedido", "ativo")
               for a in chamado.acessos):
        db.add(AcessoSuporte(projeto_id=payload.projeto_id, chamado_id=chamado.id))
        db.add(MensagemChamado(chamado_id=chamado.id, autor_id=usuario.id, do_suporte=True,
                               texto="O suporte pediu para VER o projeto deste chamado (sem alterar nada). "
                                     "Quem edita o projeto pode autorizar aqui, pelo prazo que escolher."))
        chamado.status, chamado.atualizado_em = StatusChamado.AGUARDANDO_CLIENTE, agora
        salvar(db)
    db.expire(chamado)
    return _ler(db, _carregar(db, chamado_id))


# ---------- SAC: mensagem colada e caixa de entrada (e-mails sem empresa reconhecida) ----------


@router.post("/sac/ler", response_model=LeituraSac)
def ler_mensagem_sac(payload: LerMensagemSac, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> dict:
    """O agente do SAC lê a mensagem colada e devolve o rascunho do chamado (nada é gravado ainda)."""
    return sac.ler_mensagem(db, payload.texto, payload.remetente)


def _mensagem_sac_read(m: MensagemSac) -> MensagemSacRead:
    return MensagemSacRead(id=m.id, canal=m.canal, remetente=m.remetente, assunto=m.assunto, texto=m.texto,
                           recebida_em=m.recebida_em, empresa_id=m.empresa_id,
                           empresa_nome=m.empresa.nome if m.empresa else None, chamado_id=m.chamado_id)


@router.get("/sac/caixa", response_model=List[MensagemSacRead])
def caixa_do_sac(db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> List[MensagemSacRead]:
    """E-mails do SAC que ainda não viraram chamado (remetente sem empresa reconhecida)."""
    return [_mensagem_sac_read(m) for m in db.scalars(select(MensagemSac).where(
        MensagemSac.chamado_id.is_(None), MensagemSac.descartada_em.is_(None)).order_by(MensagemSac.id.desc()).limit(200))]


@router.post("/sac/caixa/{mensagem_id}/ler", response_model=LeituraSac)
def ler_da_caixa(mensagem_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> dict:
    mensagem = db.get(MensagemSac, mensagem_id)
    if mensagem is None:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada.")
    texto = f"Assunto: {mensagem.assunto}\n\n{mensagem.texto}" if mensagem.assunto else mensagem.texto
    return sac.ler_mensagem(db, texto, mensagem.remetente, canal_padrao=mensagem.canal)


@router.delete("/sac/caixa/{mensagem_id}", status_code=status.HTTP_204_NO_CONTENT)
def descartar_da_caixa(mensagem_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(operador)) -> None:
    """Spam ou engano: sai da caixa (fica registrada)."""
    mensagem = db.get(MensagemSac, mensagem_id)
    if mensagem is None:
        raise HTTPException(status_code=404, detail="Mensagem não encontrada.")
    mensagem.descartada_em = mensagem.descartada_em or agora_utc()
    auditoria.registrar(db, "sac.mensagem_descartada", "mensagem_sac", mensagem.id, usuario=usuario)
    salvar(db)
