# MVP Controle de Estoque Local — Casa dos Parafusos e Ferragens São José

Aplicação desktop em Python (`tkinter` + `sqlite3`) desenvolvida para apoiar o controle de produtos, movimentações de entrada e saída, alertas de estoque mínimo e backup local da **Casa dos Parafusos e Ferragens São José** (Vila Arens – Jundiaí/SP).

## Funcionalidades Principais
- **Tela 1 — Consulta e Filtro:** Busca por código ou nome, filtro rápido de itens em estoque mínimo (`[!] ESTOQUE MINIMO`) e seleção de item.
- **Tela 2 — Cadastro e Movimentação:** Cadastro de novos produtos (`RF01`) e registro de entradas e saídas (`RF03`) com validação de regras e saldo disponível.
- **Tela 3 — Alertas e Resultados:** Visualização do último resultado, itens em reposição prioritária, histórico recente e backup local (`RF05`).
- **Acessibilidade:** Contraste alto, indicadores combinando texto, símbolo e cor, ajuste de tamanho de fonte (`A-` / `A+`) e navegação com suporte a teclado.

## Como Executar Localmente
```bash
python prototipo.py

## Acesso do administrador (somente para avaliação)
Na tela inicial, clique em "Entrar Proprietario".
Senha: projetocod

Os dados do banco são fictícios.