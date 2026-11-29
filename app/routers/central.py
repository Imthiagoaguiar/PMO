"""
Central de suporte do OPERADOR (admin da plataforma): indicadores ao vivo, mapa, agentes, IPs públicos,
ocorrências e chamados. Não lê conteúdo de projeto: só vê o nome do projeto de um chamado quando o cliente
autorizou o acesso de suporte (ou enquanto OPERADOR_VE_CONTEUDO estiver ligado).
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import auditoria, suporte
from app.config import settings
from app.database import get_db
from app.deps import IdPath, exigir_papel, salvar
from app.models import (
    AcessoSuporte,
    Agente,
    Chamado,
    Empresa,
    MensagemChamado,
    Ocorrencia,
    PapelUsuario,
    Projeto,
    StatusChamado,
    Usuario,
)
from app.routers.suporte import chamado_read, pessoa_curta, resumo_chamado
from app.schemas_suporte import (
    AgenteRead,
    AtualizarChamado,
    ChamadoDoSac,
    ChamadoRead,
    ChamadoResumo,
    CodigoAgente,
    IpPublico,
    MensagemNova,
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


@router.get("/agentes", response_model=List[AgenteRead])
def agentes(empresa_id: Optional[int] = Query(None, ge=1), db: Session = Depends(get_db),
            _: Usuario = Depends(operador)) -> List[AgenteRead]:
    consulta = select(Agente).options(selectinload(Agente.empresa)).order_by(Agente.empresa_id, Agente.nome)
    if empresa_id:
        consulta = consulta.where(Agente.empresa_id == empresa_id)
    agora = agora_utc()
    lista = [suporte.agente_read(a, agora) for a in db.scalars(consulta)]
    ordem = {"erro": 0, "alerta": 1, "desligado": 2, "ok": 3, "revogado": 4}
    return sorted(lista, key=lambda a: (ordem[a.situacao], a.empresa_nome, a.nome))


@router.get("/ocorrencias", response_model=List[OcorrenciaRead])
def ocorrencias(abertas: bool = True, limite: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                _: Usuario = Depends(operador)) -> List[OcorrenciaRead]:
    consulta = select(Ocorrencia).options(selectinload(Ocorrencia.empresa), selectinload(Ocorrencia.agente))
    if abertas:
        consulta = consulta.where(Ocorrencia.resolvida_em.is_(None))
    return [suporte.ocorrencia_read(o) for o in db.scalars(consulta.order_by(Ocorrencia.id.desc()).limit(limite))]


@router.post("/ocorrencias/{ocorrencia_id}/resolver", response_model=OcorrenciaRead)
def resolver_ocorrencia(ocorrencia_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> OcorrenciaRead:
    ocorrencia = db.get(Ocorrencia, ocorrencia_id)
    if ocorrencia is None:
        raise HTTPException(status_code=404, detail="Ocorrência não encontrada.")
    ocorrencia.resolvida_em = ocorrencia.resolvida_em or agora_utc()
    salvar(db)
    return suporte.ocorrencia_read(ocorrencia)


@router.post("/empresas/{empresa_id}/codigo-agente", response_model=CodigoAgente, status_code=status.HTTP_201_CREATED)
def gerar_codigo_agente(empresa_id: IdPath, db: Session = Depends(get_db), usuario: Usuario = Depends(operador)) -> CodigoAgente:
    """Para a primeira instalação (depois, o TI/RH da empresa gera os seus). O código anterior deixa de valer."""
    empresa = db.get(Empresa, empresa_id)
    if empresa is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    return trocar_codigo_agente(db, empresa, usuario)


def trocar_codigo_agente(db: Session, empresa: Empresa, usuario: Usuario) -> CodigoAgente:
    codigo = suporte.novo_codigo_instalacao()
    empresa.codigo_agente_hash = suporte.hash_segredo(suporte.normalizar_codigo(codigo))
    empresa.codigo_agente_criado_em = agora_utc()
    auditoria.registrar(db, "agente.codigo_gerado", "empresa", empresa.id, usuario=usuario)
    salvar(db)
    return CodigoAgente(codigo=codigo, criado_em=empresa.codigo_agente_criado_em)


@router.get("/empresas/{empresa_id}/pessoas", response_model=List[PessoaCurta])
def pessoas_da_empresa(empresa_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> list:
    """Para registrar um chamado do SAC em nome de alguém da empresa."""
    return [pessoa_curta(u) for u in db.scalars(select(Usuario).where(
        Usuario.empresa_id == empresa_id, Usuario.ativo.is_(True)).order_by(Usuario.nome))]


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
    leitura = chamado_read(chamado, mostrar_projeto=autorizado or settings.operador_ve_conteudo, pode_autorizar=False)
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
def registrar_chamado(payload: ChamadoDoSac, db: Session = Depends(get_db), usuario: Usuario = Depends(operador)) -> ChamadoRead:
    """Chamado que chegou pelo SAC, e-mail ou telefone."""
    if db.get(Empresa, payload.empresa_id) is None:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    if payload.aberto_por_id is not None:
        pessoa = db.get(Usuario, payload.aberto_por_id)
        if pessoa is None or pessoa.empresa_id != payload.empresa_id:
            raise HTTPException(status_code=422, detail="Essa pessoa não é da empresa do chamado.")
    if payload.agente_id is not None:
        agente = db.get(Agente, payload.agente_id)
        if agente is None or agente.empresa_id != payload.empresa_id:
            raise HTTPException(status_code=422, detail="Esse computador não é da empresa do chamado.")
    chamado = Chamado(empresa_id=payload.empresa_id, aberto_por_id=payload.aberto_por_id, registrado_por_id=usuario.id,
                      canal=payload.canal, titulo=payload.titulo, descricao=payload.descricao, gravidade=payload.gravidade,
                      agente_id=payload.agente_id)
    db.add(chamado)
    db.flush()
    auditoria.registrar(db, "chamado.registrado", "chamado", chamado.id, usuario=usuario, detalhes={"canal": payload.canal})
    salvar(db)
    return _ler(db, _carregar(db, chamado.id))


@router.get("/chamados/{chamado_id}", response_model=ChamadoRead)
def ver_chamado(chamado_id: IdPath, db: Session = Depends(get_db), _: Usuario = Depends(operador)) -> ChamadoRead:
    return _ler(db, _carregar(db, chamado_id))


@router.patch("/chamados/{chamado_id}", response_model=ChamadoRead)
def atualizar_chamado(chamado_id: IdPath, payload: AtualizarChamado, db: Session = Depends(get_db),
                      usuario: Usuario = Depends(operador)) -> ChamadoRead:
    chamado = _carregar(db, chamado_id)
    mudancas = payload.model_dump(exclude_unset=True)
    if "agente_id" in mudancas and mudancas["agente_id"] is not None:
        agente = db.get(Agente, mudancas["agente_id"])
        if agente is None or agente.empresa_id != chamado.empresa_id:
            raise HTTPException(status_code=422, detail="Esse computador não é da empresa do chamado.")
    for campo, valor in mudancas.items():
        if valor is not None or campo == "agente_id":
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
