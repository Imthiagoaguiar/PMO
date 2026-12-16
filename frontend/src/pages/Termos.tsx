import type { ReactNode } from "react"
import { Link } from "react-router"

import { TelaDaMarca } from "@/components/Logo"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

function Secao({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-base font-semibold">{titulo}</h2>
      <div className="grid gap-2 text-sm leading-relaxed text-muted-foreground">{children}</div>
    </section>
  )
}

/**
 * /termos: termos de uso e privacidade (aberta, sem login). RASCUNHO para revisão jurídica: descreve o que o sistema
 * faz de verdade (cifra, acesso de suporte, rastreador de erros, indicadores e uso de IA). Mantenha em dia com o código.
 */
export function Termos() {
  return (
    <TelaDaMarca className="justify-start">
      <Card className="w-full max-w-3xl">
        <CardHeader>
          <CardTitle className="text-xl">Termos de uso e privacidade</CardTitle>
          <CardDescription>Como o KRONO trata os dados da sua empresa. Versão de 29/11/2026.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-6">
          <Secao titulo="1. Os projetos são da sua empresa">
            <p>Cada empresa cliente é isolada: ninguém de outra empresa vê nada da sua. Dentro da empresa, cada área (por exemplo, PMO de TI e
              PMO de Administração) só vê os próprios projetos e aqueles para os quais a pessoa foi convidada. Quem aprova as contas é o TI/RH da
              sua empresa.</p>
          </Secao>
          <Secao titulo="2. Dados cifrados">
            <p>Os textos dos projetos (nomes, tarefas, comentários, orçamento descrito, histórico), os arquivos anexados e os backups ficam
              cifrados com uma chave exclusiva da sua empresa. Quem obtiver só o banco de dados, um backup ou o disco não consegue lê-los.</p>
          </Secao>
          <Secao titulo="3. O suporte só vê o seu projeto com autorização">
            <p>Para resolver um chamado, o suporte do KRONO pode pedir para ver um projeto. Só quem edita o projeto pode autorizar, por um prazo
              (4, 24 ou 72 horas), e pode cortar o acesso a qualquer momento. O acesso é somente leitura, e cada entrada do suporte fica registrada no
              histórico do projeto.</p>
          </Secao>
          <Secao titulo="4. Rastreador de erros">
            <p>O KRONO tem um rastreador de erros que funciona em segundo plano, sem nada para você ver ou fazer. Ele serve só para encontrarmos e
              corrigirmos falhas do sistema. Quando algo quebra (um erro no servidor ou uma tela que não abre), ele registra:</p>
            <ul className="list-disc space-y-1 pl-5">
              <li>o tipo do erro e a mensagem técnica, já limpa: textos entre aspas, números, e-mails e endereços são trocados por marcadores;</li>
              <li>a pilha de chamadas, ou seja, em que parte do código do KRONO o erro aconteceu;</li>
              <li>a tela onde aconteceu (sem os números de identificação), a versão do sistema e o navegador;</li>
              <li>o endereço IP, para estimar a cidade, e a empresa, quando você está logado.</li>
            </ul>
            <p><strong>Ele nunca registra</strong> o que você digita, o conteúdo dos projetos, arquivos, telas (prints) ou teclas.</p>
          </Secao>
          <Secao titulo="5. Indicadores de uso">
            <p>Para o suporte e a segurança, registramos quando você entra e sai, por quanto tempo usa, o IP e a cidade aproximada (calculada no
              nosso próprio servidor, sem enviar o IP a terceiros).</p>
          </Secao>
          <Secao titulo="6. Atendimento e inteligência artificial">
            <p>As mensagens dos chamados de suporte (o que você escreve ao suporte e os e-mails enviados ao SAC) são lidas por uma IA de terceiro
              (Groq), que resume, classifica e sugere uma resposta ao atendente. Uma pessoa sempre decide o que é respondido. Nada dos seus
              projetos é enviado junto.</p>
            <p>Para corrigir o código do KRONO, usamos uma IA de terceiro (Claude, da Anthropic). Ela recebe apenas o código-fonte do KRONO e os
              erros do rastreador já limpos: nunca chamados, nomes de empresas, pessoas, IPs ou conteúdo de projetos.</p>
          </Secao>
          <Secao titulo="7. Seus direitos (LGPD)">
            <p>Você pode pedir acesso, correção ou exclusão dos seus dados pessoais ao TI/RH da sua empresa ou ao nosso suporte, pelo menu
              Suporte do sistema.</p>
          </Secao>
          <p className="text-xs text-muted-foreground">Rascunho em revisão jurídica.</p>
          <Link to="/login" className="text-sm font-medium hover:underline">Voltar</Link>
        </CardContent>
      </Card>
    </TelaDaMarca>
  )
}
