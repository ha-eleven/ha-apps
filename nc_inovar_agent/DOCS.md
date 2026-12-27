# NC Inovar Agente

Liga este Home Assistant ao **NC Inovar - HA Manager**, através do NetBird. A app só faz ligações para o servidor da NC Inovar e não abre portas para a internet.

## Instalar

1. Confirme que a app **NetBird** está ligada neste Home Assistant.
2. No HA Manager, abra o cliente, **Preparação**, e crie o código de ligação.
3. Aqui, em **Configuração**, cole a linha completa em **Código de ligação** e guarde.
4. Em **Informações**, active **Iniciar no arranque**, **Watchdog** e **Mostrar na barra lateral**, e inicie a app.
5. Abra **NC Inovar** na barra lateral. Se a ligação falhar, a página mostra em que passo.

## Para o cliente

Quando a NC Inovar precisa de entrar na casa, aparece um pedido. Abra **NC Inovar** na barra lateral e escolha **Aceitar** ou **Recusar**. Só as pessoas escolhidas podem responder. O acesso termina sozinho à hora indicada e pode ser terminado antes, no mesmo sítio.

## O que a app permite ao HA Manager

**Sempre:** ler o estado do sistema, dos equipamentos e das automações; perguntar aos equipamentos se respondem; criar e enviar cópias de segurança encriptadas; instalar actualizações; reiniciar.

**Só depois de o cliente aceitar, e até à hora combinada:** abrir o Home Assistant num único computador da NC Inovar, com uma conta temporária; alterar automações.

**Só depois de o cliente aceitar cada uma, ou com pré-autorização:** guardar uma automação escrita com um assistente de IA e confirmada pela NC Inovar. As que destrancam, desarmam ou abrem portas perguntam sempre.

Qualquer outro comando é recusado aqui, mesmo que venha do HA Manager.

## Assistente de IA (Claude)

A NC Inovar pode pedir autorização para um assistente de IA ver esta casa: equipamentos, estados, automações e registos. O pedido diz por quantos dias e o cliente pode escolher menos. Sem autorização, o assistente só conhece o nome da casa.

O assistente não fala com esta app nem com este Home Assistant. Só escreve propostas no HA Manager. Nada é guardado sem duas confirmações: a da NC Inovar e a do cliente.

O agente lê cada automação antes de a mostrar. Só aceita acções normais da casa, com os equipamentos escolhidos um a um. Recusa comandos do sistema, pedidos à internet, webhooks e tudo o que não conhece.

## Zigbee2MQTT

O agente lê o Zigbee2MQTT através do MQTT do Home Assistant. Não é preciso configurar nada aqui. No Zigbee2MQTT, em **Settings**, convém ter:

- **Availability** activo, para saber quem está online;
- **Advanced, Last seen** diferente de *disable*, para saber o último contacto.

Só escreve no MQTT para perguntar (`<equipamento>/get`) e, no máximo uma vez por dia, para pedir ao Zigbee2MQTT que repita o que sabe, com a mesma mensagem que o Home Assistant envia quando arranca. Nunca liga nem desliga equipamentos.

Os equipamentos a pilhas estão a dormir e não respondem a perguntas. Depois de trocar a pilha, prima o botão do equipamento: o estado muda sozinho.

## Portas

Só abrem no endereço NetBird, só durante uma sessão aprovada e só para o computador que fez o pedido.

| Porta | Uso |
|---|---|
| 18123 | Home Assistant |
