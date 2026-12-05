import os
import shutil
import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import ttk


# =====================================================================
# CAMADA DE PERSISTÊNCIA E DADOS FICTÍCIOS (SQLite Local)
# =====================================================================
class RepositorioEstoque:
    """Gerencia o banco SQLite local em arquivo único com dados fictícios."""

    def __init__(self, caminho_db="prototipo_loja_parafusos.db"):
        self.caminho_db = caminho_db
        self._inicializar_banco()

    def _conectar(self):
        """Abre conexão local parametrizada com o arquivo SQLite."""
        return sqlite3.connect(self.caminho_db)

    def _inicializar_banco(self):
        """Cria as tabelas e popula registros fictícios caso estejam vazias."""
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS produtos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codigo TEXT NOT NULL UNIQUE,
                    nome TEXT NOT NULL,
                    preco_unitario REAL NOT NULL,
                    estoque_atual INTEGER NOT NULL,
                    estoque_minimo INTEGER NOT NULL,
                    ativo INTEGER NOT NULL DEFAULT 1
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS movimentacoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codigo_produto TEXT NOT NULL,
                    nome_produto TEXT NOT NULL,
                    tipo_movimento TEXT NOT NULL,
                    quantidade INTEGER NOT NULL,
                    estoque_resultante INTEGER NOT NULL,
                    observacao TEXT NOT NULL,
                    data_hora TEXT NOT NULL
                )
            """)

            cursor.execute("SELECT COUNT(*) FROM produtos")
            if cursor.fetchone()[0] == 0:
                itens_ficticios = [
                    ("COD-001", "Parafuso Sextavado M8 x 30 mm", 0.45, 95, 200, 1),
                    ("COD-002", "Arruela Lisa 3/8 pol Zincada", 0.20, 850, 300, 1),
                    ("COD-003", "Porca Sextavada M8 Inox", 0.35, 140, 250, 1),
                    ("COD-004", "Buchas de Nylon 8 mm (Pct 50)", 6.90, 42, 20, 1),
                    ("COD-005", "Conexao Joelho PVC 3/4 Rosca", 2.80, 18, 30, 1),
                    ("COD-006", "Parafuso Philips 4 x 40 mm", 0.15, 1400, 500, 1),
                ]
                cursor.executemany("""
                    INSERT INTO produtos
                    (codigo, nome, preco_unitario, estoque_atual, estoque_minimo, ativo)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, itens_ficticios)

            cursor.execute("SELECT COUNT(*) FROM movimentacoes")
            if cursor.fetchone()[0] == 0:
                agora = datetime.now().strftime("%d/%m/%Y %H:%M")
                movs_ficticias = [
                    ("COD-001", "Parafuso Sextavado M8 x 30 mm", "SAIDA", 25, 95, "Atendimento balcao teste", agora),
                    ("COD-005", "Conexao Joelho PVC 3/4 Rosca", "SAIDA", 12, 18, "Reposicao pendente no pedido", agora),
                    ("COD-002", "Arruela Lisa 3/8 pol Zincada", "ENTRADA", 200, 850, "Entrada de lote demonstracao", agora),
                ]
                cursor.executemany("""
                    INSERT INTO movimentacoes
                    (codigo_produto, nome_produto, tipo_movimento, quantidade, estoque_resultante, observacao, data_hora)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, movs_ficticias)
            conn.commit()

    def listar_produtos(self, termo_busca="", apenas_alerta=False):
        """Consulta produtos filtrando por código/nome e opcionalmente por estoque baixo."""
        termo = f"%{termo_busca.strip()}%"
        with self._conectar() as conn:
            cursor = conn.cursor()
            if apenas_alerta:
                cursor.execute("""
                    SELECT codigo, nome, preco_unitario, estoque_atual, estoque_minimo
                    FROM produtos
                    WHERE ativo = 1
                      AND estoque_atual <= estoque_minimo
                      AND (codigo LIKE ? OR nome LIKE ?)
                    ORDER BY codigo ASC
                """, (termo, termo))
            else:
                cursor.execute("""
                    SELECT codigo, nome, preco_unitario, estoque_atual, estoque_minimo
                    FROM produtos
                    WHERE ativo = 1
                      AND (codigo LIKE ? OR nome LIKE ?)
                    ORDER BY codigo ASC
                """, (termo, termo))
            return cursor.fetchall()

    def cadastrar_produto(self, codigo, nome, preco_unitario, estoque_inicial, estoque_minimo):
        """Cadastra novo produto com validação explícita de regras."""
        codigo_limpo = codigo.strip().upper()
        nome_limpo = nome.strip()

        if not codigo_limpo or not nome_limpo:
            return False, "Informe o codigo e o nome do produto antes de confirmar."
        if preco_unitario < 0:
            return False, "O preco unitario nao pode ser negativo. Informe um valor igual ou maior que 0,00."
        if estoque_inicial < 0 or estoque_minimo < 0:
            return False, "Os valores de estoque inicial e estoque minimo devem ser maiores ou iguais a zero."

        try:
            with self._conectar() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO produtos
                    (codigo, nome, preco_unitario, estoque_atual, estoque_minimo, ativo)
                    VALUES (?, ?, ?, ?, ?, 1)
                """, (codigo_limpo, nome_limpo, preco_unitario, estoque_inicial, estoque_minimo))
                conn.commit()
            return True, f"Produto {codigo_limpo} ({nome_limpo}) cadastrado com sucesso. Estoque atual: {estoque_inicial} un."
        except sqlite3.IntegrityError:
            return False, f"O codigo '{codigo_limpo}' ja esta cadastrado. Informe um codigo diferente."
        except sqlite3.Error:
            return False, "Nao foi possivel concluir o cadastro no banco local. Verifique os campos e tente novamente."

    def registrar_movimentacao(self, codigo, tipo_movimento, quantidade, observacao):
        """Registra ENTRADA ou SAIDA atualizando o estoque_atual e o histórico."""
        tipo = tipo_movimento.strip().upper()
        obs_limpa = observacao.strip() or "Registro operacional"

        if not codigo:
            return False, "Selecione um produto valido para registrar a movimentacao."
        if tipo not in ("ENTRADA", "SAIDA"):
            return False, "Escolha o tipo de movimentacao como ENTRADA ou SAIDA."
        if quantidade <= 0:
            return False, "A quantidade deve ser maior que zero. Informe um numero inteiro positivo."

        try:
            with self._conectar() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT nome, estoque_atual, estoque_minimo
                    FROM produtos
                    WHERE codigo = ? AND ativo = 1
                """, (codigo,))
                linha = cursor.fetchone()
                if not linha:
                    return False, f"Produto '{codigo}' nao localizado. Selecione um item ativo na lista."

                nome_prod, estoque_atual, estoque_minimo = linha
                if tipo == "SAIDA" and quantidade > estoque_atual:
                    return (
                        False,
                        f"Saida bloqueada: estoque disponivel de {nome_prod} e {estoque_atual} un. "
                        f"Informe uma quantidade de 1 a {estoque_atual} un."
                    )

                novo_estoque = estoque_atual + quantidade if tipo == "ENTRADA" else estoque_atual - quantidade
                data_hora = datetime.now().strftime("%d/%m/%Y %H:%M")

                cursor.execute("""
                    UPDATE produtos
                    SET estoque_atual = ?
                    WHERE codigo = ?
                """, (novo_estoque, codigo))

                cursor.execute("""
                    INSERT INTO movimentacoes
                    (codigo_produto, nome_produto, tipo_movimento, quantidade, estoque_resultante, observacao, data_hora)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (codigo, nome_prod, tipo, quantidade, novo_estoque, obs_limpa, data_hora))
                conn.commit()

                alerta_txt = (
                    " [!] ESTOQUE MINIMO ATINGIDO"
                    if novo_estoque <= estoque_minimo
                    else " [OK] ESTOQUE ADEQUADO"
                )
                return (
                    True,
                    f"{tipo} de {quantidade} un. registrada para {codigo} ({nome_prod}). "
                    f"Estoque atualizado: {novo_estoque} un. | Situacao:{alerta_txt}"
                )
        except sqlite3.Error:
            return False, "Nao foi possivel registrar a movimentacao no banco local. Tente novamente."

    def executar_backup_local(self):
        """Gera cópia local do arquivo .db na pasta de backups do projeto."""
        try:
            pasta_backup = os.path.join(os.path.dirname(os.path.abspath(self.caminho_db)), "backups_locais")
            os.makedirs(pasta_backup, exist_ok=True)
            carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
            destino = os.path.join(pasta_backup, f"backup_estoque_{carimbo}.db")
            shutil.copy2(self.caminho_db, destino)
            return True, f"Backup local concluido em {datetime.now().strftime('%d/%m/%Y %H:%M')} (pasta backups_locais)."
        except OSError:
            return False, "Falha ao salvar o arquivo de backup local. Verifique a permissao da pasta de destino."

    def listar_alertas_e_historico(self):
        """Retorna itens em estoque mínimo e movimentações recentes para a Tela 3."""
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT codigo, nome, estoque_atual, estoque_minimo
                FROM produtos
                WHERE ativo = 1 AND estoque_atual <= estoque_minimo
                ORDER BY codigo ASC
            """)
            alertas = cursor.fetchall()

            cursor.execute("""
                SELECT codigo_produto, nome_produto, tipo_movimento, quantidade, estoque_resultante, data_hora, observacao
                FROM movimentacoes
                ORDER BY id DESC
                LIMIT 8
            """)
            historico = cursor.fetchall()
        return alertas, historico


# =====================================================================
# APLICAÇÃO DESKTOP COM 3 TELAS E RECURSOS DE ACESSIBILIDADE
# =====================================================================
class AplicativoPrototipoEstoque(tk.Tk):
    """Janela principal com alto contraste, foco visível, atalhos e 3 telas."""

    def __init__(self, repo: RepositorioEstoque):
        super().__init__()
        self.repo = repo

        # Paleta de alto contraste (fundo claro, texto escuro, destaques com texto + símbolo + cor)
        self.bg_app = "#F4F6F9"
        self.bg_card = "#FFFFFF"
        self.bg_header = "#102A43"
        self.fg_header = "#FFFFFF"
        self.fg_texto = "#102A43"
        self.fg_mutado = "#334E68"
        self.cor_primaria = "#0B5ED7"
        self.cor_primaria_ativa = "#084298"
        self.cor_alerta_bg = "#FFF4E5"
        self.cor_alerta_fg = "#8A2C00"
        self.cor_ok_bg = "#E6F4EA"
        self.cor_ok_fg = "#135E29"
        self.cor_erro_bg = "#FDE8E8"
        self.cor_erro_fg = "#9B1C1C"

        self.tamanho_fonte = 11
        self.ultimo_status_msg = "Sistema pronto para consulta e registro no balcao (modo local)."
        self.ultimo_status_tipo = "ok"  # "ok", "alerta" ou "erro"
        self.produto_selecionado = None

        self.title("Prototipo MVP — Controle de Estoque Local (3 Telas)")
        self.geometry("1180x810")
        self.minsize(1020, 720)
        self.configure(bg=self.bg_app)

        self._configurar_estilos()
        self._construir_estrutura_base()
        self._configurar_atalhos()
        self.mostrar_tela("tela1")

    def _configurar_estilos(self):
        """Configura estilos ttk com fontes legíveis e destaque de foco."""
        estilo = ttk.Style(self)
        estilo.theme_use("clam")

        fonte_base = ("Segoe UI", self.tamanho_fonte)
        fonte_negrito = ("Segoe UI", self.tamanho_fonte, "bold")

        estilo.configure(
            "Treeview",
            font=fonte_base,
            rowheight=32,
            background="#FFFFFF",
            fieldbackground="#FFFFFF",
            foreground=self.fg_texto,
        )
        estilo.configure(
            "Treeview.Heading",
            font=fonte_negrito,
            background="#D9E2EC",
            foreground=self.fg_texto,
            relief="flat",
        )
        estilo.map(
            "Treeview",
            background=[("selected", "#B6D4FE")],
            foreground=[("selected", "#052C65")],
        )

    def _configurar_atalhos(self):
        """Permite navegação rápida por teclado sem depender apenas do mouse."""
        self.bind_all("<Control-1>", lambda _e: self.mostrar_tela("tela1"))
        self.bind_all("<Control-2>", lambda _e: self.mostrar_tela("tela2"))
        self.bind_all("<Control-3>", lambda _e: self.mostrar_tela("tela3"))

    def _criar_botao_acessivel(self, pai, texto, comando, destaque=False):
        """Cria botão com área clicável ampla, alto contraste e borda visível ao focar."""
        bg_normal = self.cor_primaria if destaque else "#E2E8F0"
        fg_normal = "#FFFFFF" if destaque else self.fg_texto
        bg_foco = "#FFD166"
        fg_foco = "#102A43"

        btn = tk.Button(
            pai,
            text=texto,
            command=comando,
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=bg_normal,
            fg=fg_normal,
            activebackground=self.cor_primaria_ativa if destaque else "#CBD5E1",
            activeforeground=fg_normal,
            relief="solid",
            bd=2,
            padx=14,
            pady=8,
            cursor="hand2",
            takefocus=True,
        )

        # Destaca visualmente quando o controle recebe foco via teclado (Tab)
        def ao_ganhar_foco(_event, b=btn, cor_f=bg_foco, tx_f=fg_foco):
            b.configure(bg=cor_f, fg=tx_f, bd=3)

        def ao_perder_foco(_event, b=btn, cor_n=bg_normal, tx_n=fg_normal):
            b.configure(bg=cor_n, fg=tx_n, bd=2)

        btn.bind("<FocusIn>", ao_ganhar_foco)
        btn.bind("<FocusOut>", ao_perder_foco)
        return btn

    def _construir_estrutura_base(self):
        """Monta cabeçalho fixo com navegação entre as 3 telas e ajuste de fonte."""
        barra_topo = tk.Frame(self, bg=self.bg_header, padx=16, pady=10)
        barra_topo.pack(fill="x")

        tk.Label(
            barra_topo,
            text="CASA DOS PARAFUSOS E FERRAGENS — CONTROLE DE ESTOQUE (LOCAL)",
            font=("Segoe UI", self.tamanho_fonte + 2, "bold"),
            bg=self.bg_header,
            fg=self.fg_header,
        ).pack(side="left")

        controles_topo = tk.Frame(barra_topo, bg=self.bg_header)
        controles_topo.pack(side="right")

        btn_menos = tk.Button(
            controles_topo,
            text="A- Fonte",
            command=lambda: self.alterar_tamanho_fonte(-1),
            font=("Segoe UI", 10, "bold"),
            bg="#243B53",
            fg="#FFFFFF",
            relief="solid",
            bd=1,
            padx=8,
            pady=4,
            takefocus=True,
        )
        btn_menos.pack(side="left", padx=(0, 6))

        btn_mais = tk.Button(
            controles_topo,
            text="A+ Fonte",
            command=lambda: self.alterar_tamanho_fonte(1),
            font=("Segoe UI", 10, "bold"),
            bg="#243B53",
            fg="#FFFFFF",
            relief="solid",
            bd=1,
            padx=8,
            pady=4,
            takefocus=True,
        )
        btn_mais.pack(side="left")

        # Barra de navegação entre as 3 telas obrigatórias
        nav_frame = tk.Frame(self, bg="#E6ECF2", padx=16, pady=8)
        nav_frame.pack(fill="x")

        self.botoes_nav = {}
        rotulos_telas = [
            ("tela1", "1. Consulta e Filtro (Entrada)"),
            ("tela2", "2. Cadastro e Movimentacao"),
            ("tela3", "3. Alertas e Resultados"),
        ]
        for chave, rotulo in rotulos_telas:
            btn = self._criar_botao_acessivel(
                nav_frame,
                texto=rotulo,
                comando=lambda c=chave: self.mostrar_tela(c),
                destaque=(chave == "tela1"),
            )
            btn.pack(side="left", padx=(0, 8))
            self.botoes_nav[chave] = btn

        self.container_telas = tk.Frame(self, bg=self.bg_app, padx=16, pady=12)
        self.container_telas.pack(fill="both", expand=True)

        self.frames_telas = {
            "tela1": self._construir_tela1(self.container_telas),
            "tela2": self._construir_tela2(self.container_telas),
            "tela3": self._construir_tela3(self.container_telas),
        }
        for frame in self.frames_telas.values():
            frame.place(relx=0, rely=0, relwidth=1, relheight=1)

    def alterar_tamanho_fonte(self, delta):
        """Ajusta o tamanho da fonte entre 10 e 15 pt mantendo layout legível."""
        novo = max(10, min(15, self.tamanho_fonte + delta))
        if novo != self.tamanho_fonte:
            self.tamanho_fonte = novo
            self._configurar_estilos()
            tela_atual = next((k for k, v in self.frames_telas.items() if v.winfo_ismapped()), "tela1")
            for f in self.frames_telas.values():
                f.destroy()
            self.frames_telas = {
                "tela1": self._construir_tela1(self.container_telas),
                "tela2": self._construir_tela2(self.container_telas),
                "tela3": self._construir_tela3(self.container_telas),
            }
            for f in self.frames_telas.values():
                f.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.mostrar_tela(tela_atual)

    def mostrar_tela(self, chave_tela):
        """Exibe a tela selecionada e atualiza seus dados."""
        for chave, frame in self.frames_telas.items():
            if chave == chave_tela:
                frame.tkraise()
                btn = self.botoes_nav[chave]
                btn.configure(bg=self.cor_primaria, fg="#FFFFFF")
            else:
                btn = self.botoes_nav[chave]
                btn.configure(bg="#E2E8F0", fg=self.fg_texto)

        if chave_tela == "tela1":
            self.atualizar_tabela_tela1()
        elif chave_tela == "tela2":
            self.sincronizar_combos_tela2()
        elif chave_tela == "tela3":
            self.atualizar_tela3()

    # =================================================================
    # TELA 1 — ENTRADA PRINCIPAL / CONSULTA E FILTRO DE ESTOQUE
    # =================================================================
    def _construir_tela1(self, pai):
        frame = tk.Frame(pai, bg=self.bg_app)

        cab = tk.Frame(frame, bg=self.bg_card, padx=14, pady=8, relief="solid", bd=1)
        cab.pack(fill="x", pady=(0, 8))

        tk.Label(
            cab,
            text="Tela 1 — Consulta e Filtro de Estoque (Entrada Principal)",
            font=("Segoe UI", self.tamanho_fonte + 2, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")

        tk.Label(
            cab,
            text="Pesquise por codigo ou nome do produto, filtre itens em estoque minimo ou avance para movimentar/cadastrar.",
            font=("Segoe UI", self.tamanho_fonte),
            bg=self.bg_card,
            fg=self.fg_mutado,
        ).pack(anchor="w", pady=(2, 8))

        controles = tk.Frame(cab, bg=self.bg_card)
        controles.pack(fill="x")

        tk.Label(
            controles,
            text="Buscar produto (codigo ou nome):",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(side="left", padx=(0, 6))

        self.var_busca = tk.StringVar()
        entrada_busca = tk.Entry(
            controles,
            textvariable=self.var_busca,
            font=("Segoe UI", self.tamanho_fonte),
            width=28,
            relief="solid",
            bd=2,
            takefocus=True,
        )
        entrada_busca.pack(side="left", padx=(0, 8), ipady=4)
        entrada_busca.bind("<KeyRelease>", lambda _e: self.atualizar_tabela_tela1())

        self.var_apenas_alerta = tk.BooleanVar(value=False)
        check_alerta = tk.Checkbutton(
            controles,
            text="[!] Somente Estoque Minimo",
            variable=self.var_apenas_alerta,
            command=self.atualizar_tabela_tela1,
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.cor_alerta_fg,
            activebackground=self.bg_card,
            takefocus=True,
        )
        check_alerta.pack(side="left", padx=(0, 10))

        self._criar_botao_acessivel(
            controles, "Limpar Filtro", self._limpar_filtro_tela1, destaque=False
        ).pack(side="left", padx=(0, 8))

        self._criar_botao_acessivel(
            controles, "Movimentar / Cadastrar", lambda: self.mostrar_tela("tela2"), destaque=True
        ).pack(side="right")

        # Tabela de produtos
        tabela_card = tk.Frame(frame, bg=self.bg_card, padx=10, pady=8, relief="solid", bd=1)
        tabela_card.pack(fill="both", expand=True, pady=(0, 8))

        colunas = ("codigo", "nome", "preco", "estoque_atual", "estoque_minimo", "situacao")
        self.tree_produtos = ttk.Treeview(tabela_card, columns=colunas, show="headings", height=7)
        cabecalhos = {
            "codigo": ("Codigo", 110, "center"),
            "nome": ("Produto", 360, "w"),
            "preco": ("Preco Unit.", 120, "e"),
            "estoque_atual": ("Estoque Atual", 130, "e"),
            "estoque_minimo": ("Estoque Minimo", 135, "e"),
            "situacao": ("Situacao (Texto + Simbolo + Cor)", 220, "center"),
        }
        for col, (titulo, largura, ancoragem) in cabecalhos.items():
            self.tree_produtos.heading(col, text=titulo)
            self.tree_produtos.column(col, width=largura, anchor=ancoragem)

        self.tree_produtos.tag_configure("alerta", background=self.cor_alerta_bg, foreground=self.cor_alerta_fg)
        self.tree_produtos.tag_configure("ok", background=self.cor_ok_bg, foreground=self.cor_ok_fg)
        self.tree_produtos.bind("<<TreeviewSelect>>", self._ao_selecionar_produto_tela1)

        rolagem = ttk.Scrollbar(tabela_card, orient="vertical", command=self.tree_produtos.yview)
        self.tree_produtos.configure(yscrollcommand=rolagem.set)
        self.tree_produtos.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        # Rodapé da Tela 1 com ações diretas
        rodape = tk.Frame(frame, bg=self.bg_card, padx=14, pady=8, relief="solid", bd=1)
        rodape.pack(fill="x", side="bottom")

        self.lbl_item_selecionado = tk.Label(
            rodape,
            text="Item selecionado: nenhum (selecione uma linha para movimentar direto).",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        )
        self.lbl_item_selecionado.pack(side="left")

        self._criar_botao_acessivel(
            rodape, "Ver Alertas e Resultados", lambda: self.mostrar_tela("tela3"), destaque=False
        ).pack(side="right", padx=(8, 0))

        self._criar_botao_acessivel(
            rodape, "Backup Local (.db)", self._acao_backup_local, destaque=False
        ).pack(side="right")

        return frame

    def _limpar_filtro_tela1(self):
        self.var_busca.set("")
        self.var_apenas_alerta.set(False)
        self.atualizar_tabela_tela1()

    def _ao_selecionar_produto_tela1(self, _event):
        selecao = self.tree_produtos.selection()
        if not selecao:
            return
        valores = self.tree_produtos.item(selecao[0], "values")
        if valores:
            self.produto_selecionado = valores[0]
            self.lbl_item_selecionado.configure(
                text=f"Item selecionado: {valores[0]} — {valores[1]} (Estoque: {valores[3]} un.)"
            )

    def atualizar_tabela_tela1(self):
        """Recarrega a tabela de produtos aplicando o filtro atual."""
        for item in self.tree_produtos.get_children():
            self.tree_produtos.delete(item)

        itens = self.repo.listar_produtos(
            termo_busca=self.var_busca.get(),
            apenas_alerta=self.var_apenas_alerta.get(),
        )
        for codigo, nome, preco, est_atual, est_min in itens:
            if est_atual <= est_min:
                situacao = "[!] ESTOQUE MINIMO"
                tag = "alerta"
            else:
                situacao = "[OK] NORMAL"
                tag = "ok"

            self.tree_produtos.insert(
                "",
                "end",
                values=(codigo, nome, f"R$ {preco:.2f}", f"{est_atual} un.", f"{est_min} un.", situacao),
                tags=(tag,),
            )

    # =================================================================
    # TELA 2 — EXECUÇÃO CENTRAL: CADASTRO E MOVIMENTAÇÃO DE ESTOQUE
    # =================================================================
    def _construir_tela2(self, pai):
        frame = tk.Frame(pai, bg=self.bg_app)

        cab = tk.Frame(frame, bg=self.bg_card, padx=14, pady=8, relief="solid", bd=1)
        cab.pack(fill="x", pady=(0, 8))

        tk.Label(
            cab,
            text="Tela 2 — Execucao Central: Movimentacao de Estoque e Cadastro de Produto",
            font=("Segoe UI", self.tamanho_fonte + 2, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")

        tk.Label(
            cab,
            text="Registre entradas ou vendas (saidas) com validacao de regras ou cadastre um novo produto com rotulos claros.",
            font=("Segoe UI", self.tamanho_fonte),
            bg=self.bg_card,
            fg=self.fg_mutado,
        ).pack(anchor="w")

        colunas_frame = tk.Frame(frame, bg=self.bg_app)
        colunas_frame.pack(fill="both", expand=True)
        colunas_frame.columnconfigure(0, weight=1)
        colunas_frame.columnconfigure(1, weight=1)

        # Coluna esquerda: Movimentação (RF03)
        card_mov = tk.Frame(colunas_frame, bg=self.bg_card, padx=14, pady=12, relief="solid", bd=1)
        card_mov.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        tk.Label(
            card_mov,
            text="Registrar Entrada ou Saida (RF03)",
            font=("Segoe UI", self.tamanho_fonte + 1, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w", pady=(0, 8))

        tk.Label(
            card_mov,
            text="Produto (digite codigo/nome ou clique na seta):",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")
        self.combo_produto_mov = ttk.Combobox(card_mov, state="normal", font=("Segoe UI", self.tamanho_fonte))
        self.combo_produto_mov.pack(fill="x", pady=(2, 8), ipady=4)
        self.combo_produto_mov.bind("<KeyRelease>", self._ao_digitar_produto_mov)
        self.combo_produto_mov.bind("<Button-1>", self._ao_clicar_produto_mov)

        tk.Label(
            card_mov,
            text="Tipo de movimentacao:",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")
        self.combo_tipo_mov = ttk.Combobox(
            card_mov,
            values=["SAIDA", "ENTRADA"],
            state="readonly",
            font=("Segoe UI", self.tamanho_fonte),
        )
        self.combo_tipo_mov.set("SAIDA")
        self.combo_tipo_mov.pack(fill="x", pady=(2, 6), ipady=3)

        tk.Label(
            card_mov,
            text="Quantidade (unidades inteiras):",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")
        self.entrada_qtd_mov = tk.Entry(card_mov, font=("Segoe UI", self.tamanho_fonte), relief="solid", bd=2)
        self.entrada_qtd_mov.pack(fill="x", pady=(2, 6), ipady=3)

        tk.Label(
            card_mov,
            text="Observacao da operacao:",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")
        self.entrada_obs_mov = tk.Entry(card_mov, font=("Segoe UI", self.tamanho_fonte), relief="solid", bd=2)
        self.entrada_obs_mov.insert(0, "Venda balcao / reposicao")
        self.entrada_obs_mov.pack(fill="x", pady=(2, 8), ipady=3)

        self._criar_botao_acessivel(
            card_mov, "Confirmar Movimentacao", self._acao_confirmar_movimentacao, destaque=True
        ).pack(fill="x")

        # Coluna direita: Cadastro de Produto (RF01)
        card_cad = tk.Frame(colunas_frame, bg=self.bg_card, padx=14, pady=10, relief="solid", bd=1)
        card_cad.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        tk.Label(
            card_cad,
            text="Cadastrar Novo Produto (RF01)",
            font=("Segoe UI", self.tamanho_fonte + 1, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w", pady=(0, 6))

        def criar_campo_cadastro(rotulo_texto, valor_padrao=""):
            tk.Label(
                card_cad,
                text=rotulo_texto,
                font=("Segoe UI", self.tamanho_fonte, "bold"),
                bg=self.bg_card,
                fg=self.fg_texto,
            ).pack(anchor="w")
            campo = tk.Entry(card_cad, font=("Segoe UI", self.tamanho_fonte), relief="solid", bd=2)
            if valor_padrao:
                campo.insert(0, valor_padrao)
            campo.pack(fill="x", pady=(2, 4), ipady=2)
            return campo

        self.cad_codigo = criar_campo_cadastro("Codigo do produto (ex.: COD-007):", "COD-007")
        self.cad_nome = criar_campo_cadastro("Nome / especificacao do produto:", "Parafuso Frances 1/4 x 50 mm")
        self.cad_preco = criar_campo_cadastro("Preco unitario (R$):", "0.55")
        self.cad_estoque_ini = criar_campo_cadastro("Estoque inicial (unidades):", "150")
        self.cad_estoque_min = criar_campo_cadastro("Estoque minimo de alerta (unidades):", "100")

        self._criar_botao_acessivel(
            card_cad, "Salvar Novo Produto", self._acao_salvar_produto, destaque=False
        ).pack(fill="x", pady=(6, 0))

        # Faixa de feedback ampliada com orientação clara de causa e correção
        self.lbl_feedback_tela2 = tk.Label(
            frame,
            text="Pronto para registrar movimentacoes ou novos produtos.",
            font=("Segoe UI", self.tamanho_fonte + 1, "bold"),
            bg=self.cor_ok_bg,
            fg=self.cor_ok_fg,
            padx=16,
            pady=18,
            height=3,
            relief="solid",
            bd=2,
            wraplength=1080,
            justify="left",
        )
        self.lbl_feedback_tela2.pack(fill="x", side="bottom", pady=(10, 0))

        return frame

    def _ao_clicar_produto_mov(self, _event=None):
        """Recarrega todas as opções se o campo estiver vazio ao clicar."""
        texto = self.combo_produto_mov.get().strip()
        if not texto:
            produtos = self.repo.listar_produtos()
            self.combo_produto_mov["values"] = [
                f"{cod} - {nome} (Estoque: {est} un.)" for cod, nome, _, est, _ in produtos
            ]

    def _ao_digitar_produto_mov(self, event):
        """Filtra a lista suspensa enquanto o usuário digita dentro do próprio campo."""
        if event.keysym in ("Up", "Down", "Left", "Right", "Return", "Tab", "Escape"):
            return

        termo = self.combo_produto_mov.get().strip()
        if " - " in termo and "(Estoque:" in termo:
            return

        correspondencias = self.repo.listar_produtos(termo_busca=termo)
        opcoes = [f"{cod} - {nome} (Estoque: {est} un.)" for cod, nome, _, est, _ in correspondencias]
        self.combo_produto_mov["values"] = opcoes

        if opcoes and termo:
            self.combo_produto_mov.tk.call("ttk::combobox::Post", self.combo_produto_mov._w)
            self.combo_produto_mov.focus_set()
            self.combo_produto_mov.icursor(tk.END)

    def sincronizar_combos_tela2(self):
        """Atualiza a lista de produtos na movimentação e pré-seleciona item da Tela 1."""
        produtos = self.repo.listar_produtos()
        opcoes = [f"{cod} - {nome} (Estoque: {est} un.)" for cod, nome, _, est, _ in produtos]
        self.combo_produto_mov["values"] = opcoes

        if opcoes:
            indice_alvo = 0
            if self.produto_selecionado:
                for idx, cod, *_ in [(i, *p) for i, p in enumerate(produtos)]:
                    if cod == self.produto_selecionado:
                        indice_alvo = idx
                        break
            self.combo_produto_mov.current(indice_alvo)

    def _set_feedback_tela2(self, mensagem, tipo="ok"):
        if tipo == "erro":
            self.lbl_feedback_tela2.configure(text=f"[ERRO] {mensagem}", bg=self.cor_erro_bg, fg=self.cor_erro_fg)
        elif tipo == "alerta":
            self.lbl_feedback_tela2.configure(text=f"[!] {mensagem}", bg=self.cor_alerta_bg, fg=self.cor_alerta_fg)
        else:
            self.lbl_feedback_tela2.configure(text=f"[OK] {mensagem}", bg=self.cor_ok_bg, fg=self.cor_ok_fg)
        self.ultimo_status_msg = mensagem
        self.ultimo_status_tipo = tipo

    def _acao_confirmar_movimentacao(self):
        selecao = self.combo_produto_mov.get().strip()
        if not selecao:
            self._set_feedback_tela2("Digite ou selecione um produto na lista antes de confirmar.", tipo="erro")
            return

        if " - " in selecao:
            codigo = selecao.split(" - ", 1)[0].strip().upper()
        else:
            correspondencias = self.repo.listar_produtos(termo_busca=selecao)
            if len(correspondencias) == 1:
                codigo = correspondencias[0][0]
            elif len(correspondencias) > 1:
                self._set_feedback_tela2(
                    f"Encontrados {len(correspondencias)} itens para '{selecao}'. Clique na seta e escolha o item exato.",
                    tipo="erro",
                )
                return
            else:
                codigo = selecao.upper()

        tipo = self.combo_tipo_mov.get().strip()
        obs = self.entrada_obs_mov.get()

        try:
            quantidade = int(self.entrada_qtd_mov.get().strip())
        except ValueError:
            self._set_feedback_tela2(
                "A quantidade deve ser um numero inteiro (ex.: 10). Corrija o campo de quantidade.",
                tipo="erro",
            )
            return

        ok, msg = self.repo.registrar_movimentacao(codigo, tipo, quantidade, obs)
        if not ok:
            self._set_feedback_tela2(msg, tipo="erro")
            return

        tipo_banner = "alerta" if "ESTOQUE MINIMO ATINGIDO" in msg else "ok"
        self._set_feedback_tela2(msg, tipo=tipo_banner)
        self.entrada_qtd_mov.delete(0, "end")
        self.sincronizar_combos_tela2()

    def _acao_salvar_produto(self):
        codigo = self.cad_codigo.get()
        nome = self.cad_nome.get()
        obs_erro = "Verifique os campos numericos: use ponto ou virgula para preco (ex.: 0.55) e inteiros para estoque."

        try:
            preco = float(self.cad_preco.get().strip().replace(",", "."))
            est_ini = int(self.cad_estoque_ini.get().strip())
            est_min = int(self.cad_estoque_min.get().strip())
        except ValueError:
            self._set_feedback_tela2(obs_erro, tipo="erro")
            return

        ok, msg = self.repo.cadastrar_produto(codigo, nome, preco, est_ini, est_min)
        if not ok:
            self._set_feedback_tela2(msg, tipo="erro")
            return

        self._set_feedback_tela2(msg, tipo="ok")
        self.sincronizar_combos_tela2()

    # =================================================================
    # TELA 3 — ALERTAS, CONFIRMAÇÕES E RESULTADOS OPERACIONAIS
    # =================================================================
    def _construir_tela3(self, pai):
        frame = tk.Frame(pai, bg=self.bg_app)

        cab = tk.Frame(frame, bg=self.bg_card, padx=14, pady=10, relief="solid", bd=1)
        cab.pack(fill="x", pady=(0, 10))

        tk.Label(
            cab,
            text="Tela 3 — Alertas de Estoque Minimo, Confirmacoes e Resultados",
            font=("Segoe UI", self.tamanho_fonte + 2, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w")

        tk.Label(
            cab,
            text="Acompanhe o ultimo resultado registrado, os itens em estoque minimo (texto + simbolo + cor) e o historico recente.",
            font=("Segoe UI", self.tamanho_fonte),
            bg=self.bg_card,
            fg=self.fg_mutado,
        ).pack(anchor="w")

        self.banner_resultado_tela3 = tk.Label(
            frame,
            text="",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            padx=12,
            pady=10,
            relief="solid",
            bd=1,
            wraplength=1040,
            justify="left",
        )
        self.banner_resultado_tela3.pack(fill="x", pady=(0, 10))

        meio = tk.Frame(frame, bg=self.bg_app)
        meio.pack(fill="both", expand=True)
        meio.columnconfigure(0, weight=1)
        meio.columnconfigure(1, weight=1)

        # Painel de alertas de estoque mínimo
        painel_alertas = tk.Frame(meio, bg=self.bg_card, padx=12, pady=10, relief="solid", bd=1)
        painel_alertas.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        tk.Label(
            painel_alertas,
            text="[!] Itens em Estoque Minimo (Reposicao Prioritaria)",
            font=("Segoe UI", self.tamanho_fonte + 1, "bold"),
            bg=self.bg_card,
            fg=self.cor_alerta_fg,
        ).pack(anchor="w", pady=(0, 6))

        self.lista_alertas = tk.Listbox(
            painel_alertas,
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.cor_alerta_bg,
            fg=self.cor_alerta_fg,
            relief="solid",
            bd=1,
            height=8,
        )
        self.lista_alertas.pack(fill="both", expand=True)

        # Painel de histórico recente
        painel_hist = tk.Frame(meio, bg=self.bg_card, padx=12, pady=10, relief="solid", bd=1)
        painel_hist.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        tk.Label(
            painel_hist,
            text="Ultimas Movimentacoes Registradas",
            font=("Segoe UI", self.tamanho_fonte + 1, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        ).pack(anchor="w", pady=(0, 6))

        self.lista_historico = tk.Listbox(
            painel_hist,
            font=("Segoe UI", self.tamanho_fonte),
            bg="#F8FAFC",
            fg=self.fg_texto,
            relief="solid",
            bd=1,
            height=8,
        )
        self.lista_historico.pack(fill="both", expand=True)

        acoes_t3 = tk.Frame(frame, bg=self.bg_card, padx=14, pady=8, relief="solid", bd=1)
        acoes_t3.pack(fill="x", pady=(10, 0))

        self._criar_botao_acessivel(
            acoes_t3, "Voltar para Consulta (Tela 1)", lambda: self.mostrar_tela("tela1"), destaque=False
        ).pack(side="left", padx=(0, 8))

        self._criar_botao_acessivel(
            acoes_t3, "Registrar Reposicao / Movimentacao (Tela 2)", lambda: self.mostrar_tela("tela2"), destaque=True
        ).pack(side="left")

        self._criar_botao_acessivel(
            acoes_t3, "Executar Backup Local", self._acao_backup_local, destaque=False
        ).pack(side="right")

        return frame

    def _acao_backup_local(self):
        ok, msg = self.repo.executar_backup_local()
        self.ultimo_status_msg = msg
        self.ultimo_status_tipo = "ok" if ok else "erro"
        self.atualizar_tela3()
        self.mostrar_tela("tela3")

    def atualizar_tela3(self):
        """Atualiza banner de resultado, lista de alertas e histórico recente."""
        if self.ultimo_status_tipo == "erro":
            self.banner_resultado_tela3.configure(
                text=f"[ERRO] Ultimo resultado: {self.ultimo_status_msg}",
                bg=self.cor_erro_bg,
                fg=self.cor_erro_fg,
            )
        elif self.ultimo_status_tipo == "alerta":
            self.banner_resultado_tela3.configure(
                text=f"[!] ATENCAO: {self.ultimo_status_msg}",
                bg=self.cor_alerta_bg,
                fg=self.cor_alerta_fg,
            )
        else:
            self.banner_resultado_tela3.configure(
                text=f"[OK] Ultimo resultado: {self.ultimo_status_msg}",
                bg=self.cor_ok_bg,
                fg=self.cor_ok_fg,
            )

        alertas, historico = self.repo.listar_alertas_e_historico()

        self.lista_alertas.delete(0, "end")
        if not alertas:
            self.lista_alertas.insert("end", "[OK] Nenhum item abaixo ou no estoque minimo no momento.")
        else:
            for cod, nome, est_atual, est_min in alertas:
                self.lista_alertas.insert(
                    "end",
                    f"[!] ESTOQUE MINIMO — {cod} {nome} | Atual: {est_atual} un. / Min: {est_min} un.",
                )

        self.lista_historico.delete(0, "end")
        for cod, nome, tipo, qtd, est_res, data_hora, obs in historico:
            sinal = "+" if tipo == "ENTRADA" else "-"
            hora_curta = data_hora.split(" ")[-1] if " " in data_hora else data_hora
            self.lista_historico.insert(
                "end",
                f"[{hora_curta}] {tipo} ({sinal}{qtd}) {cod} -> Estoque: {est_res} un.",
            )


# =====================================================================
# PONTO DE ENTRADA COM TRATAMENTO SEGURO DE ERROS
# =====================================================================
def main():
    try:
        repositorio = RepositorioEstoque()
        app = AplicativoPrototipoEstoque(repositorio)
        app.mainloop()
    except Exception as exc:
        print(f"Falha ao iniciar o prototipo local: {exc}")


if __name__ == "__main__":
    main()