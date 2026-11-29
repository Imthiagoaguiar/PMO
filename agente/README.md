# Agente de monitoramento do OMPY

Fica rodando em cada computador do cliente e manda a saúde da máquina para a central de suporte, a cada minuto:
- o nome do computador e o sistema;
- o uso de CPU, memória e disco;
- se o computador alcança o OMPY e com que demora;
- os erros de conexão.

**Nunca** manda arquivos, telas, teclas digitadas nem nada dos projetos. Pela origem do envio, a central sabe a cidade aproximada.

Precisa apenas do Python 3.8 ou mais novo. Quando o app desktop existir, o agente vai junto com ele.

## Instalar (TI/RH do cliente)

1. No OMPY, entre em **Acessos → Computadores → Gerar código de instalação** e anote o código, por exemplo `OMPY-7KQ2-M9XD-4TRA`.
2. Em cada computador, rode:

   ```bash
   python3 ompy_agente.py instalar --servidor https://api.ompy.com.br --codigo OMPY-7KQ2-M9XD-4TRA
   python3 ompy_agente.py uma-vez   # testa: manda um status e mostra a resposta
   ```

3. Deixe o agente ligado como serviço do sistema (as instruções estão abaixo).

O token do computador fica em `~/.ompy-agente/config.json`, com permissão 600. Para tirar um computador (devolvido, perdido ou formatado), use **Acessos → Computadores → Desligar**: o token dele deixa de valer na hora. Gerar um código novo não derruba os computadores que já estão instalados.

## Deixar rodando

### macOS (launchd)

Salve como `~/Library/LaunchAgents/br.com.ompy.agente.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>br.com.ompy.agente</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>/opt/ompy/ompy_agente.py</string><string>rodar</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
```

Depois rode:

```bash
launchctl load ~/Library/LaunchAgents/br.com.ompy.agente.plist
```

### Windows

Crie uma tarefa no Agendador de Tarefas: **Ao fazer logon**, com a ação `pythonw.exe C:\ompy\ompy_agente.py rodar`.

### Linux

Crie um serviço do systemd com `ExecStart=/usr/bin/python3 /opt/ompy/ompy_agente.py rodar` e `Restart=always`.

## Na central do operador

| Situação | Quando aparece |
|---|---|
| **ok** | Tudo normal. |
| **alerta** | CPU, memória ou disco acima de 90%, ou conexão com mais de 3 s de demora. |
| **erro** | O computador não alcança o OMPY, ou houve erros desde o último envio. |
| **desligado** | Sem notícia há mais de 3 minutos. |

Cada problema novo vira uma ocorrência no mapa, com a cidade de onde veio. Enquanto o problema continuar, não se repete a cada minuto.
