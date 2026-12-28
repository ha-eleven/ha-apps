# 1.5.0

- A página passa a ter um só ecrã. “Apps e integrações” e “Pessoas” saíram: a NC Inovar trata disso no HA Manager, e um Dono continua a ter de aceitar cada instalação.
- O Dono pode apagar uma conversa fechada, ou todas. Desaparece desta página para todos na casa. A NC Inovar guarda a cópia dela durante o prazo que a página indica.
- “Não ficou resolvido” volta a abrir um caso fechado há menos de 7 dias.
- A página mostra o progresso do que está a ser instalado ou apagado, e quem pode aceitar pedidos.

Precisa do HA Manager 1.6.0. Actualize primeiro o HA Manager. Não é preciso um código de ligação novo.

# 1.4.0

- Página nova, que se actualiza sozinha: Início, Apps e integrações, Pessoas. Tem um botão “Actualizar” e diz quando foi lida.
- Chat com a NC Inovar. Cada problema é um caso, com quem está a ajudar, como ficou e os casos anteriores.
- Papéis: o Dono instala, apaga e deixa o Claude escrever. O Morador fala no chat e, se o Dono deixar, aceita acessos e automações.
- O Dono instala e apaga apps, extensões do Marketplace e integrações. É feita uma cópia de segurança antes de apagar.
- Pedidos novos: instalar, apagar, e deixar o assistente de IA (Claude) ligar equipamentos e guardar automações durante 1, 7 ou 30 dias. Só um Dono pode aceitar.
- “O que o Claude fez”, com botão para desfazer.
- “Últimas visitas e alterações” pode ser limpa. A lista de equipamentos saiu desta página.
- O Home Assistant abre dentro do HA Manager. A porta 18123 só aceita ligações do HA Manager.

Precisa do HA Manager 1.5.0. Actualize primeiro o HA Manager e a regra de rede do NetBird (nc-painel para nc-clientes, TCP 18123). Não é preciso um código de ligação novo.

# 1.3.0

- Pedido novo: autorizar um assistente de IA (Claude) a ver esta casa, por 1 a 90 dias. Pode ser retirado nesta página a qualquer momento.
- Pedido novo: guardar uma automação que a NC Inovar já confirmou. A página mostra o que ela faz antes de aceitar.
- O agente lê cada automação e recusa tudo o que não seja uma acção normal da casa. As que destrancam, desarmam ou abrem portas perguntam sempre, mesmo com pré-autorização.
- Deixa de usar o HA-MCP. A porta 18583 já não existe e a opção “Manter o HA-MCP desligado” desaparece.

Precisa do HA Manager 1.4.0. Não é preciso um código de ligação novo.

# 1.2.0

- Lê o estado dos equipamentos directamente no Zigbee2MQTT: online, sem resposta e último contacto verdadeiro.
- “Verificar agora”, para toda a casa ou para um equipamento, também nesta página.
- Página nova: mostra a ligação Home Assistant, NetBird, HA Manager, com o nome e a função de quem pede ou está ligado, e as últimas entradas na casa.
- Confirma que a página de entrada do HA Manager não abre a partir da casa.

Precisa do HA Manager 1.2.0. Não é preciso um código de ligação novo.

# 1.1.1

- Actualizações do Marketplace (antes HACS): o administrador lê e aceita o aviso uma vez por casa.
- Diz quando falta reiniciar o Home Assistant para acabar uma actualização.

# 1.1.0

- Primeira versão para o HA Manager 1.1.0.
