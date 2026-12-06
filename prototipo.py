import hashlib
import hmac
import os
import secrets
import shutil
import sqlite3
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk


# =====================================================================
# CAMADA DE SEGURANÇA E AUTENTICAÇÃO (RNF01 — PBKDF2-HMAC-SHA256)
# =====================================================================
class GerenciadorSeguranca:
    """Gerencia hash PBKDF2-HMAC-SHA256 com salt, sessão em memória e bloqueio progressivo."""

    ITERACOES_PBKDF2 = 260_000
    MAX_TENTATIVAS = 3
    PAUSA_BASE_SEGUNDOS = 15

    def __init__(self):
        self.usuario_autenticado = None
        self.perfil_ativo = "OPERADOR_BALCAO"
        self.tentativas_falhas = 0
        self.bloqueado_ate = 0.0

    @classmethod
    def gerar_hash_senha(cls, senha_plana: str, salt_bytes: bytes = None):
        """Gera salt aleatório (secrets.token_bytes) e hash unidirecional PBKDF2-HMAC-SHA256."""
        if salt_bytes is None:
            salt_bytes = secrets.token_bytes(16)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            senha_plana.encode("utf-8"),
            salt_bytes,
            cls.ITERACOES_PBKDF2,
        )
        return salt_bytes.hex(), dk.hex()

    @classmethod
    def verificar_senha(cls, senha_plana: str, salt_hex: str, hash_hex: str) -> bool:
        """Compara o hash derivado em tempo constante usando hmac.compare_digest."""
        try:
            salt_bytes = bytes.fromhex(salt_hex)
            _, hash_calculado = cls.gerar_hash_senha(senha_plana, salt_bytes)
            return hmac.compare_digest(hash_calculado, hash_hex)
        except ValueError:
            return False

    def esta_autenticado_admin(self) -> bool:
        """Verifica se há sessão ativa de proprietário/administrador em memória."""
        return self.usuario_autenticado is not None and self.perfil_ativo == "PROPRIETARIO"

    def tempo_restante_bloqueio(self) -> int:
        """Retorna quantos segundos faltam caso haja bloqueio temporário por tentativas falhas."""
        restante = int(self.bloqueado_ate - time.time())
        return max(0, restante)

    def registrar_falha_login(self):
        """Incrementa falhas e aplica pausa progressiva após tentativas consecutivas inválidas."""
        self.tentativas_falhas += 1
        if self.tentativas_falhas >= self.MAX_TENTATIVAS:
            multiplicador = self.tentativas_falhas - self.MAX_TENTATIVAS + 1
            self.bloqueado_ate = time.time() + (self.PAUSA_BASE_SEGUNDOS * multiplicador)

    def iniciar_sessao_admin(self, usuario: str):
        """Ativa sessão administrativa em memória e zera contador de falhas."""
        self.usuario_autenticado = usuario
        self.perfil_ativo = "PROPRIETARIO"
        self.tentativas_falhas = 0
        self.bloqueado_ate = 0.0

    def encerrar_sessao(self):
        """Limpa os dados da sessão administrativa em memória imediatamente."""
        self.usuario_autenticado = None
        self.perfil_ativo = "OPERADOR_BALCAO"


# =====================================================================
# CAMADA DE PERSISTÊNCIA E REGRAS DE NEGÓCIO (RNF02 — SQLite Parametrizado)
# =====================================================================
class RepositorioEstoque:
    """Gerencia o banco SQLite local com consultas parametrizadas e autorização por operação."""

    LIMITE_CODIGO = 20
    LIMITE_NOME = 80
    LIMITE_OBSERVACAO = 120

    def __init__(self, seguranca: GerenciadorSeguranca, caminho_db="prototipo_loja_parafusos.db"):
        self.seguranca = seguranca
        self.caminho_db = caminho_db
        self._inicializar_banco()

    def _conectar(self):
        """Abre conexão local parametrizada com o arquivo SQLite."""
        return sqlite3.connect(self.caminho_db)

    def _inicializar_banco(self):
        """Cria tabelas (incluindo usuarios_admin sem credencial hardcoded) e dados fictícios."""
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS usuarios_admin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    usuario TEXT NOT NULL UNIQUE,
                    perfil TEXT NOT NULL,
                    salt_hex TEXT NOT NULL,
                    hash_hex TEXT NOT NULL,
                    criado_em TEXT NOT NULL
                )
            """)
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

    def possui_proprietario_cadastrado(self) -> bool:
        """Verifica se já existe senha de proprietário definida localmente (sem credencial hardcoded)."""
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM usuarios_admin WHERE perfil = ?", ("PROPRIETARIO",))
            return cursor.fetchone()[0] > 0

    def configurar_senha_proprietario(self, usuario: str, senha: str, confirmacao: str):
        """Define a senha inicial do proprietário armazenando apenas salt + PBKDF2-HMAC-SHA256."""
        usuario_limpo = usuario.strip().lower()
        if not usuario_limpo or len(usuario_limpo) > 30:
            return False, "Informe um nome de usuario valido (ate 30 caracteres)."
        if len(senha) < 6:
            return False, "Por seguranca (RNF01), a senha deve ter pelo menos 6 caracteres."
        if senha != confirmacao:
            return False, "A confirmacao nao confere com a senha digitada."
        if self.possui_proprietario_cadastrado():
            return False, "Ja existe um proprietario configurado neste banco local."

        salt_hex, hash_hex = self.seguranca.gerar_hash_senha(senha)
        agora = datetime.now().strftime("%d/%m/%Y %H:%M")
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO usuarios_admin (usuario, perfil, salt_hex, hash_hex, criado_em)
                VALUES (?, ?, ?, ?, ?)
            """, (usuario_limpo, "PROPRIETARIO", salt_hex, hash_hex, agora))
            conn.commit()

        self.seguranca.iniciar_sessao_admin(usuario_limpo)
        return True, f"Senha do proprietario '{usuario_limpo}' configurada com PBKDF2-HMAC-SHA256 e sessao liberada."

    def autenticar_proprietario(self, senha: str):
        """Valida a senha informada contra o hash armazenado no SQLite com bloqueio progressivo."""
        segundos_bloqueio = self.seguranca.tempo_restante_bloqueio()
        if segundos_bloqueio > 0:
            return False, f"Acesso temporariamente pausado por tentativas invalidas. Aguarde {segundos_bloqueio}s."

        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT usuario, salt_hex, hash_hex FROM usuarios_admin WHERE perfil = ? LIMIT 1",
                ("PROPRIETARIO",),
            )
            registro = cursor.fetchone()

        if not registro:
            return False, "Nenhum proprietario configurado. Defina uma senha administrativa primeiro."

        usuario_db, salt_hex, hash_hex = registro
        if self.seguranca.verificar_senha(senha, salt_hex, hash_hex):
            self.seguranca.iniciar_sessao_admin(usuario_db)
            return True, f"Sessao administrativa liberada para '{usuario_db}'."

        self.seguranca.registrar_falha_login()
        segundos_bloqueio = self.seguranca.tempo_restante_bloqueio()
        if segundos_bloqueio > 0:
            return False, f"Senha incorreta. Bloqueio preventivo ativado por {segundos_bloqueio} segundos."
        return False, "Senha incorreta. Tente novamente ou mantenha a sessao em modo balcao."

    def alterar_senha_proprietario(self, senha_atual: str, nova_senha: str, confirmacao: str):
        """Troca a senha do proprietario, exigindo sessao ativa e a senha atual (RNF01)."""
        if not self.seguranca.esta_autenticado_admin():
            return False, "Acesso negado (RNF01): entre como Proprietario para alterar a senha."
        segundos = self.seguranca.tempo_restante_bloqueio()
        if segundos > 0:
            return False, f"Acesso temporariamente pausado por tentativas invalidas. Aguarde {segundos}s."

        usuario = self.seguranca.usuario_autenticado
        with self._conectar() as conn:
            registro = conn.execute(
                "SELECT salt_hex, hash_hex FROM usuarios_admin WHERE usuario = ?", (usuario,)
            ).fetchone()
        if not registro or not self.seguranca.verificar_senha(senha_atual, *registro):
            self.seguranca.registrar_falha_login()
            return False, "Senha atual incorreta."
        if len(nova_senha) < 6:
            return False, "A nova senha deve ter pelo menos 6 caracteres."
        if nova_senha != confirmacao:
            return False, "A confirmacao nao confere com a nova senha."
        if nova_senha == senha_atual:
            return False, "A nova senha deve ser diferente da atual."

        salt_hex, hash_hex = self.seguranca.gerar_hash_senha(nova_senha)
        with self._conectar() as conn:
            conn.execute(
                "UPDATE usuarios_admin SET salt_hex = ?, hash_hex = ? WHERE usuario = ?",
                (salt_hex, hash_hex, usuario),
            )
        self.seguranca.iniciar_sessao_admin(usuario)
        return True, "Senha do proprietario alterada com sucesso."

    def excluir_produto(self, codigo):
        """Remove o produto do cadastro, mantendo o historico (restrito ao proprietario)."""
        if not self.seguranca.esta_autenticado_admin():
            return False, "Acesso negado (RNF01): apenas o Proprietario pode excluir produtos."
        try:
            with self._conectar() as conn:
                linha = conn.execute(
                    "SELECT nome, estoque_atual FROM produtos WHERE codigo = ?", (codigo,)
                ).fetchone()
                if not linha:
                    return False, f"Produto '{codigo}' nao encontrado."
                nome, estoque = linha
                conn.execute("DELETE FROM produtos WHERE codigo = ?", (codigo,))
                conn.execute("""
                    INSERT INTO movimentacoes
                    (codigo_produto, nome_produto, tipo_movimento, quantidade, estoque_resultante, observacao, data_hora)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (codigo, nome, "EXCLUSAO", estoque, 0, "Produto excluido do cadastro",
                      datetime.now().strftime("%d/%m/%Y %H:%M")))
            return True, f"Produto {codigo} ({nome}) excluido. O codigo pode ser cadastrado novamente."
        except sqlite3.Error:
            return False, "Nao foi possivel excluir o produto no banco local."

    def listar_produtos(self, termo_busca="", apenas_alerta=False):
        """Consulta produtos por codigo/nome, com as palavras em qualquer ordem."""
        palavras = termo_busca.strip()[:self.LIMITE_NOME].split()
        condicoes = ["ativo = 1"]
        parametros = []
        if apenas_alerta:
            condicoes.append("estoque_atual <= estoque_minimo")
        for palavra in palavras:
            condicoes.append("(codigo LIKE ? OR nome LIKE ?)")
            parametros += [f"%{palavra}%", f"%{palavra}%"]
        # Apenas trechos fixos entram no SQL; o texto digitado vai como parametro (RNF02)
        with self._conectar() as conn:
            return conn.execute(
                "SELECT codigo, nome, preco_unitario, estoque_atual, estoque_minimo "
                f"FROM produtos WHERE {' AND '.join(condicoes)} ORDER BY codigo ASC",
                parametros,
            ).fetchall()

    def cadastrar_produto(self, codigo, nome, preco_unitario, estoque_inicial, estoque_minimo):
        """Cadastra novo produto exigindo sessão autenticada do proprietário (RNF01 / RNF02)."""
        if not self.seguranca.esta_autenticado_admin():
            return False, "Acesso negado (RNF01): desbloqueie a Sessao do Proprietario para cadastrar novos produtos."

        codigo_limpo = codigo.strip().upper()
        nome_limpo = nome.strip()

        if not codigo_limpo or not nome_limpo:
            return False, "Informe o codigo e o nome do produto antes de confirmar."
        if len(codigo_limpo) > self.LIMITE_CODIGO or len(nome_limpo) > self.LIMITE_NOME:
            return (
                False,
                f"Limite de texto excedido (RNF02): codigo ate {self.LIMITE_CODIGO} e nome ate {self.LIMITE_NOME} caracteres.",
            )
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

    def atualizar_preco_e_minimo(self, codigo, novo_preco, novo_estoque_minimo):
        """Atualiza preço unitário e estoque mínimo de produto existente (restrito ao proprietário)."""
        if not self.seguranca.esta_autenticado_admin():
            return False, "Acesso negado (RNF01): apenas o Proprietario autenticado pode alterar preco ou estoque minimo."

        codigo_limpo = codigo.strip().upper()
        if not codigo_limpo:
            return False, "Selecione um produto cadastrado antes de salvar a alteracao de preco."
        if novo_preco < 0:
            return False, "O preco unitario nao pode ser negativo. Informe um valor igual ou maior que 0,00."
        if novo_estoque_minimo < 0:
            return False, "O estoque minimo deve ser maior ou igual a zero."

        try:
            with self._conectar() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT nome, preco_unitario, estoque_atual FROM produtos WHERE codigo = ? AND ativo = 1",
                    (codigo_limpo,),
                )
                linha = cursor.fetchone()
                if not linha:
                    return False, f"Produto '{codigo_limpo}' nao encontrado."

                nome_prod, preco_antigo, estoque_atual = linha
                cursor.execute(
                    "UPDATE produtos SET preco_unitario = ?, estoque_minimo = ? WHERE codigo = ?",
                    (novo_preco, novo_estoque_minimo, codigo_limpo),
                )
                data_hora = datetime.now().strftime("%d/%m/%Y %H:%M")
                obs = f"Reajuste preco: R$ {preco_antigo:.2f} -> R$ {novo_preco:.2f} | Min: {novo_estoque_minimo}"
                cursor.execute("""
                    INSERT INTO movimentacoes
                    (codigo_produto, nome_produto, tipo_movimento, quantidade, estoque_resultante, observacao, data_hora)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (codigo_limpo, nome_prod, "AJUSTE", 0, estoque_atual, obs[:self.LIMITE_OBSERVACAO], data_hora))
                conn.commit()
            return (
                True,
                f"Preco de {codigo_limpo} ({nome_prod}) atualizado de R$ {preco_antigo:.2f} para R$ {novo_preco:.2f} "
                f"(Estoque min.: {novo_estoque_minimo} un.).",
            )
        except sqlite3.Error:
            return False, "Nao foi possivel atualizar o preco do produto no banco local."

    def registrar_movimentacao(self, codigo, tipo_movimento, quantidade, observacao):
        """Registra SAIDA (balcão) ou ENTRADA (restrita ao proprietário) validando regras."""
        tipo = tipo_movimento.strip().upper()
        obs_limpa = (observacao.strip() or "Registro operacional")[:self.LIMITE_OBSERVACAO]

        if not codigo:
            return False, "Selecione um produto valido para registrar a movimentacao."
        if tipo not in ("ENTRADA", "SAIDA"):
            return False, "Escolha o tipo de movimentacao como SAIDA ou ENTRADA."
        if tipo == "ENTRADA" and not self.seguranca.esta_autenticado_admin():
            return (
                False,
                "Acesso negado (RNF01): entrada de mercadorias compradas exige Sessao do Proprietario. "
                "No balcao apenas SAIDA (venda) e permitida.",
            )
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
        """Gera cópia local do arquivo .db exigindo sessão autenticada do proprietário (RNF01)."""
        if not self.seguranca.esta_autenticado_admin():
            return False, "Acesso negado (RNF01): apenas o Proprietario autenticado pode executar o backup local."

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
# CAMPO DE BUSCA DE PRODUTO (mesmo padrao da busca da Tela 1)
# =====================================================================
class BuscaProduto(tk.Frame):
    """Caixa de digitacao igual a da Tela 1, com os resultados filtrados logo abaixo."""

    def __init__(self, pai, app, ao_escolher=None, linhas=3):
        super().__init__(pai, bg=app.bg_card)
        self.app = app
        self.ao_escolher = ao_escolher
        self.produtos = []
        self.codigo = None
        self.rotulo = None  # texto exibido na caixa quando um item e escolhido

        tk.Label(self, text="Buscar produto (codigo ou nome):",
                 font=("Segoe UI", app.tamanho_fonte, "bold"),
                 bg=app.bg_card, fg=app.fg_texto).pack(anchor="w", pady=(4, 0))

        self.var_busca = tk.StringVar()
        entrada = tk.Entry(self, textvariable=self.var_busca, font=("Segoe UI", app.tamanho_fonte),
                           width=28, relief="solid", bd=2, takefocus=True)
        entrada.pack(fill="x", ipady=4)
        self.entrada = entrada
        entrada.bind("<KeyRelease>", lambda _e: self.atualizar(self.codigo))
        entrada.bind("<Return>", self._ao_enter)
        entrada.bind("<FocusIn>", lambda _e: entrada.after_idle(lambda: entrada.select_range(0, "end")))

        quadro = tk.Frame(self, bg=app.bg_card)
        quadro.pack(fill="x", pady=(4, 2))
        self.lista = tk.Listbox(quadro, font=("Segoe UI", app.tamanho_fonte), height=linhas,
                                relief="solid", bd=1, exportselection=False, activestyle="none",
                                selectbackground=app.cor_primaria, selectforeground="#FFFFFF")
        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=rolagem.set)
        rolagem.pack(side="right", fill="y")
        self.lista.pack(side="left", fill="x", expand=True)
        self.lista.bind("<<ListboxSelect>>", self._ao_clicar)

    def atualizar(self, alvo=None):
        """Filtra a lista; marca o produto alvo ou o unico resultado encontrado."""
        anterior = self.codigo
        termo = self.var_busca.get()
        if self.rotulo and termo == self.rotulo:
            # A caixa mostra o item escolhido: lista tudo e mantem a marcacao
            termo = ""
            alvo = self.codigo
        self.produtos = self.app.repo.listar_produtos(termo)
        self.lista.delete(0, "end")
        for codigo, nome, preco, estoque, _ in self.produtos:
            self.lista.insert("end", f"{codigo} - {nome} (R$ {preco:.2f} | Est: {estoque} un.)")
        codigos = [p[0] for p in self.produtos]
        if alvo in codigos:
            indice = codigos.index(alvo)
        elif len(codigos) == 1:
            indice = 0
        else:
            self.codigo = None
            if anterior and self.ao_escolher:
                self.ao_escolher()
            return
        self.codigo = codigos[indice]
        self.lista.selection_set(indice)
        self.lista.see(indice)
        if self.ao_escolher:
            self.ao_escolher()

    def _ao_clicar(self, _event=None):
        selecao = self.lista.curselection()
        if not selecao:
            return
        self.escolher(self.produtos[selecao[0]][0])

    def _ao_enter(self, _event=None):
        if self.codigo:
            self.escolher(self.codigo)

    def escolher(self, codigo):
        """Marca o produto e escreve o codigo e o nome dele na caixa de busca."""
        produto = next((p for p in self.app.repo.listar_produtos() if p[0] == codigo), None)
        if not produto:
            return
        self.codigo = codigo
        self.app.produto_selecionado = codigo
        self.rotulo = f"{produto[0]} - {produto[1]}"
        self.var_busca.set(self.rotulo)
        self.atualizar(codigo)
        self.entrada.select_range(0, "end")

    def get(self):
        """Retorna 'CODIGO - Nome' do item marcado, ou texto vazio."""
        for p in self.produtos:
            if p[0] == self.codigo:
                return f"{p[0]} - {p[1]}"
        return ""


# =====================================================================
# APLICAÇÃO DESKTOP COM 3 TELAS, CONTROLE DE SESSÃO E ACESSIBILIDADE
# =====================================================================
class AplicativoPrototipoEstoque(tk.Tk):
    """Janela principal com alto contraste, foco visível, sessão administrativa e 3 telas."""

    def __init__(self, repo: RepositorioEstoque, seguranca: GerenciadorSeguranca):
        super().__init__()
        self.repo = repo
        self.seguranca = seguranca

        # Paleta de alto contraste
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
        self.ultimo_status_tipo = "ok"
        self.produto_selecionado = None

        self.title("Prototipo MVP — Controle de Estoque Local (3 Telas + RNF01/RNF02) - VERSAO BUSCA COM ITEM ESCOLHIDO")
        self.geometry("1180x700")
        self.minsize(1020, 640)
        try:
            self.state("zoomed")  # abre maximizada no Windows
        except tk.TclError:
            pass
        self.configure(bg=self.bg_app)
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar_aplicacao)

        self._configurar_estilos()
        self._construir_estrutura_base()
        self._configurar_atalhos()
        self.atualizar_estado_sessao_ui()
        self.mostrar_tela("tela1")

    def _ao_fechar_aplicacao(self):
        """Encerra sessão administrativa em memória antes de destruir a janela (RNF01)."""
        self.seguranca.encerrar_sessao()
        self.destroy()

    def _configurar_estilos(self):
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
        estilo.configure("TNotebook", background=self.bg_card)
        estilo.configure("TNotebook.Tab", font=fonte_negrito, padding=(10, 6))
        estilo.map(
            "Treeview",
            background=[("selected", "#B6D4FE")],
            foreground=[("selected", "#052C65")],
        )

    def _configurar_atalhos(self):
        self.bind_all("<Control-Key-1>", lambda _e: self.mostrar_tela("tela1"))
        self.bind_all("<Control-Key-2>", lambda _e: self.mostrar_tela("tela2"))
        self.bind_all("<Control-Key-3>", lambda _e: self.mostrar_tela("tela3"))

    def _criar_botao_acessivel(self, pai, texto, comando, destaque=False):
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

        def ao_ganhar_foco(_event, b=btn, cor_f=bg_foco, tx_f=fg_foco):
            b.configure(bg=cor_f, fg=tx_f, bd=3)

        def ao_perder_foco(_event, b=btn, cor_n=bg_normal, tx_n=fg_normal):
            b.configure(bg=cor_n, fg=tx_n, bd=2)

        btn.bind("<FocusIn>", ao_ganhar_foco)
        btn.bind("<FocusOut>", ao_perder_foco)
        return btn

    def _construir_estrutura_base(self):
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

        self.lbl_sessao_topo = tk.Label(
            controles_topo,
            text="Sessao: Balcao (Restrito)",
            font=("Segoe UI", 10, "bold"),
            bg="#FFF4E5",
            fg="#8A2C00",
            padx=10,
            pady=4,
            relief="solid",
            bd=1,
        )
        self.lbl_sessao_topo.pack(side="left", padx=(0, 8))

        self.btn_sessao_topo = tk.Button(
            controles_topo,
            text="Entrar Proprietario",
            command=self._alternar_sessao_proprietario,
            font=("Segoe UI", 10, "bold"),
            bg="#FFD166",
            fg="#102A43",
            relief="solid",
            bd=1,
            padx=10,
            pady=4,
            cursor="hand2",
            takefocus=True,
        )
        self.btn_sessao_topo.pack(side="left", padx=(0, 12))

        tk.Button(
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
        ).pack(side="left", padx=(0, 6))

        tk.Button(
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
        ).pack(side="left")

        # Barra de navegação entre as 3 telas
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

    def _alternar_sessao_proprietario(self):
        """Abre modal de autenticação/configuração ou encerra a sessão administrativa ativa."""
        if self.seguranca.esta_autenticado_admin():
            self.seguranca.encerrar_sessao()
            self.atualizar_estado_sessao_ui()
            self._set_feedback_tela2(
                "Sessao do Proprietario encerrada. ENTRADA, reajuste de preco, cadastro e backup bloqueados.",
                tipo="alerta",
            )
            return

        modal = tk.Toplevel(self)
        modal.title("Autenticacao do Proprietario (RNF01)")
        modal.geometry("460x380")
        modal.configure(bg=self.bg_card)
        modal.transient(self)
        modal.grab_set()

        primeiro_acesso = not self.repo.possui_proprietario_cadastrado()

        titulo = (
            "Primeiro Acesso — Definir Senha do Proprietario"
            if primeiro_acesso
            else "Desbloquear Acesso Administrativo (Proprietario)"
        )
        tk.Label(
            modal,
            text=titulo,
            font=("Segoe UI", 12, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
            wraplength=420,
        ).pack(anchor="w", padx=16, pady=(14, 6))

        subtitulo = (
            "Nenhuma senha hardcoded existe no sistema. Defina usuario e senha (armazenada com PBKDF2-HMAC-SHA256):"
            if primeiro_acesso
            else "Informe a senha do Proprietario para liberar ENTRADA, reajuste de preco, cadastro e backup:"
        )
        tk.Label(
            modal,
            text=subtitulo,
            font=("Segoe UI", 10),
            bg=self.bg_card,
            fg=self.fg_mutado,
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 10))

        ent_usuario = None
        if primeiro_acesso:
            tk.Label(modal, text="Usuario administrativo:", font=("Segoe UI", 10, "bold"), bg=self.bg_card).pack(
                anchor="w", padx=16
            )
            ent_usuario = tk.Entry(modal, font=("Segoe UI", 11), relief="solid", bd=2)
            ent_usuario.insert(0, "proprietario")
            ent_usuario.pack(fill="x", padx=16, pady=(2, 8))

        tk.Label(modal, text="Senha (campo mascarado):", font=("Segoe UI", 10, "bold"), bg=self.bg_card).pack(
            anchor="w", padx=16
        )
        ent_senha = tk.Entry(modal, show="*", font=("Segoe UI", 11), relief="solid", bd=2)
        ent_senha.pack(fill="x", padx=16, pady=(2, 8))
        ent_senha.focus_set()

        ent_confirma = None
        if primeiro_acesso:
            tk.Label(modal, text="Confirme a senha:", font=("Segoe UI", 10, "bold"), bg=self.bg_card).pack(
                anchor="w", padx=16
            )
            ent_confirma = tk.Entry(modal, show="*", font=("Segoe UI", 11), relief="solid", bd=2)
            ent_confirma.pack(fill="x", padx=16, pady=(2, 8))

        lbl_erro_modal = tk.Label(
            modal,
            text="",
            font=("Segoe UI", 9, "bold"),
            bg=self.bg_card,
            fg=self.cor_erro_fg,
            wraplength=420,
            justify="left",
        )
        lbl_erro_modal.pack(anchor="w", padx=16, pady=(2, 6))

        def confirmar_modal(_event=None):
            if primeiro_acesso:
                ok, msg = self.repo.configurar_senha_proprietario(
                    ent_usuario.get(), ent_senha.get(), ent_confirma.get()
                )
            else:
                ok, msg = self.repo.autenticar_proprietario(ent_senha.get())

            if not ok:
                lbl_erro_modal.configure(text=f"[ERRO] {msg}")
                return

            self.atualizar_estado_sessao_ui()
            self._set_feedback_tela2(msg, tipo="ok")
            modal.destroy()

        ent_senha.bind("<Return>", confirmar_modal)
        if ent_confirma:
            ent_confirma.bind("<Return>", confirmar_modal)

        botoes_modal = tk.Frame(modal, bg=self.bg_card)
        botoes_modal.pack(fill="x", padx=16, pady=(4, 12))

        self._criar_botao_acessivel(botoes_modal, "Confirmar", confirmar_modal, destaque=True).pack(side="left")
        self._criar_botao_acessivel(botoes_modal, "Cancelar", modal.destroy, destaque=False).pack(
            side="left", padx=(8, 0)
        )

    def atualizar_estado_sessao_ui(self):
        """Atualiza visualmente o status da sessão e habilita/bloqueia controles protegidos."""
        admin_ativo = self.seguranca.esta_autenticado_admin()
        if admin_ativo:
            self.lbl_sessao_topo.configure(
                text=f"[OK] Proprietario: {self.seguranca.usuario_autenticado}",
                bg=self.cor_ok_bg,
                fg=self.cor_ok_fg,
            )
            self.btn_sessao_topo.configure(text="Sair / Bloquear", bg="#FDE8E8", fg="#9B1C1C")
        else:
            self.lbl_sessao_topo.configure(
                text="[!] Sessao: Balcao (Admin Bloqueado)",
                bg=self.cor_alerta_bg,
                fg=self.cor_alerta_fg,
            )
            self.btn_sessao_topo.configure(text="Entrar Proprietario", bg="#FFD166", fg="#102A43")

        self._atualizar_painel_admin()

    def alterar_tamanho_fonte(self, delta):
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
            self.atualizar_estado_sessao_ui()
            self.mostrar_tela(tela_atual)

    def mostrar_tela(self, chave_tela):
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
            width=40,
            relief="solid",
            bd=2,
            takefocus=True,
        )
        entrada_busca.pack(side="left", padx=(0, 8), ipady=4)
        entrada_busca.bind(
            "<FocusIn>", lambda _e: entrada_busca.after_idle(lambda: entrada_busca.select_range(0, "end")))
        self.entrada_busca_t1 = entrada_busca
        self.texto_escolhido_t1 = None
        self._criar_botao_acessivel(
            controles, "Vender Selecionado >", self._vender_selecionado, destaque=True
        ).pack(side="left", padx=(0, 12))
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
        # Atalhos de venda: duplo clique na linha, ou Enter na tabela e no campo de busca
        self.tree_produtos.bind("<Double-1>", self._ao_duplo_clique_tela1)
        self.tree_produtos.bind("<Return>", self._vender_selecionado)
        entrada_busca.bind("<Return>", self._vender_selecionado)

        rolagem = ttk.Scrollbar(tabela_card, orient="vertical", command=self.tree_produtos.yview)
        self.tree_produtos.configure(yscrollcommand=rolagem.set)
        self.tree_produtos.pack(side="left", fill="both", expand=True)
        rolagem.pack(side="right", fill="y")

        rodape = tk.Frame(frame, bg=self.bg_card, padx=14, pady=8, relief="solid", bd=1)
        rodape.pack(fill="x", side="bottom")

        self.lbl_item_selecionado = tk.Label(
            rodape,
            text="Duplo clique no produto (ou Enter) para vender.",
            font=("Segoe UI", self.tamanho_fonte, "bold"),
            bg=self.bg_card,
            fg=self.fg_texto,
        )
        self.lbl_item_selecionado.pack(side="left")

        self._criar_botao_acessivel(
            rodape, "Ver Alertas e Resultados", lambda: self.mostrar_tela("tela3"), destaque=False
        ).pack(side="right", padx=(8, 0))

        self._criar_botao_acessivel(
            rodape, "Backup Local (Admin)", self._acao_backup_local, destaque=False
        ).pack(side="right")

        return frame

    def _limpar_filtro_tela1(self):
        self.var_busca.set("")
        self.texto_escolhido_t1 = None
        self.produto_selecionado = None
        self.var_apenas_alerta.set(False)
        self.atualizar_tabela_tela1()

    def _ao_selecionar_produto_tela1(self, _event):
        selecao = self.tree_produtos.selection()
        if not selecao:
            return
        valores = self.tree_produtos.item(selecao[0], "values")
        if valores:
            self.produto_selecionado = valores[0]
            # Mostra na caixa de busca qual item foi escolhido
            self.texto_escolhido_t1 = f"{valores[0]} - {valores[1]}"
            self.var_busca.set(self.texto_escolhido_t1)
            self.entrada_busca_t1.select_range(0, "end")
            self.lbl_item_selecionado.configure(
                text=f"Item selecionado: {valores[0]} — {valores[1]} (Estoque: {valores[3]} un.)"
            )

    def _ao_duplo_clique_tela1(self, event):
        linha = self.tree_produtos.identify_row(event.y)
        if linha:  # ignora duplo clique no cabecalho ou em area vazia
            self.tree_produtos.selection_set(linha)
            self._vender_selecionado()

    def _vender_selecionado(self, _event=None):
        """Leva o produto da Tela 1 direto para a venda no balcao, sem nova busca."""
        selecao = self.tree_produtos.selection()
        linhas = self.tree_produtos.get_children()
        if not selecao and len(linhas) == 1:
            selecao = linhas
        if not selecao:
            self.lbl_item_selecionado.configure(
                text="[!] Clique no produto na tabela antes de vender.")
            return "break"
        self.produto_selecionado = self.tree_produtos.item(selecao[0], "values")[0]
        self.entrada_qtd_mov.delete(0, "end")
        self.combo_produto_mov.escolher(self.produto_selecionado)
        self.mostrar_tela("tela2")
        self._set_feedback_tela2("Produto selecionado. Digite a quantidade e aperte Enter.", tipo="ok")
        self.entrada_qtd_mov.focus_set()
        return "break"

    def atualizar_tabela_tela1(self):
        for item in self.tree_produtos.get_children():
            self.tree_produtos.delete(item)

        escolhido = bool(self.texto_escolhido_t1) and self.var_busca.get() == self.texto_escolhido_t1
        itens = self.repo.listar_produtos(
            termo_busca="" if escolhido else self.var_busca.get(),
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

        if escolhido:
            for linha in self.tree_produtos.get_children():
                if self.tree_produtos.item(linha, "values")[0] == self.texto_escolhido_t1.split(" - ", 1)[0]:
                    self.tree_produtos.selection_set(linha)
                    self.tree_produtos.see(linha)
                    break

    # =================================================================
    # TELA 2 — EXECUÇÃO CENTRAL: MOVIMENTAÇÃO, REAJUSTE E CADASTRO
    # =================================================================
    def _construir_tela2(self, pai):
        frame = tk.Frame(pai, bg=self.bg_app)
        fonte = ("Segoe UI", self.tamanho_fonte)
        negrito = ("Segoe UI", self.tamanho_fonte, "bold")

        self.lbl_feedback_tela2 = tk.Label(
            frame, text="Pronto para registrar vendas.", font=negrito,
            bg=self.cor_ok_bg, fg=self.cor_ok_fg, padx=12, pady=8,
            relief="solid", bd=1, wraplength=1000)
        self.lbl_feedback_tela2.pack(fill="x", side="bottom", pady=(8, 0))

        colunas = tk.Frame(frame, bg=self.bg_app)
        colunas.pack(fill="both", expand=True)
        colunas.columnconfigure(0, weight=1, uniform="col")
        colunas.columnconfigure(1, weight=1, uniform="col")
        colunas.rowconfigure(0, weight=1)

        def rotulo(pai_w, texto):
            tk.Label(pai_w, text=texto, font=negrito, bg=self.bg_card,
                     fg=self.fg_texto).pack(anchor="w", pady=(4, 0))

        def campo(pai_w, texto):
            rotulo(pai_w, texto)
            e = tk.Entry(pai_w, font=fonte, relief="solid", bd=2)
            e.pack(fill="x", ipady=2)
            return e


        balcao = tk.Frame(colunas, bg=self.bg_card, padx=16, pady=10, relief="solid", bd=1)
        balcao.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        tk.Label(balcao, text="Balcao: Registrar Venda", bg=self.bg_card, fg=self.fg_texto,
                 font=("Segoe UI", self.tamanho_fonte + 2, "bold")).pack(anchor="w")

        self.combo_produto_mov = BuscaProduto(balcao, self, self._atualizar_total_venda, linhas=4)
        self.combo_produto_mov.pack(fill="x")
        self.entrada_qtd_mov = campo(balcao, "Quantidade vendida:")
        self.entrada_qtd_mov.bind("<KeyRelease>", self._atualizar_total_venda)
        self.entrada_qtd_mov.bind("<Return>", lambda _e: self._acao_confirmar_movimentacao())
        self.entrada_obs_mov = campo(balcao, "Observacao:")
        self.entrada_obs_mov.insert(0, "Venda balcao")
        self.lbl_total_venda = tk.Label(
            balcao, text="TOTAL: R$ 0,00", font=("Segoe UI", self.tamanho_fonte + 3, "bold"),
            bg=self.cor_ok_bg, fg=self.cor_ok_fg, relief="solid", bd=1, pady=6)
        self.lbl_total_venda.pack(fill="x", pady=(10, 0))
        self._criar_botao_acessivel(balcao, "Confirmar Venda", self._acao_confirmar_movimentacao,
                                    destaque=True).pack(fill="x", pady=(8, 0))

        admin = tk.Frame(colunas, bg=self.bg_card, padx=16, pady=10, relief="solid", bd=1)
        admin.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        tk.Label(admin, text="Administracao (Proprietario)", bg=self.bg_card, fg=self.fg_texto,
                 font=("Segoe UI", self.tamanho_fonte + 2, "bold")).pack(anchor="w", pady=(0, 8))

        self.painel_bloqueado = tk.Frame(admin, bg=self.cor_alerta_bg, padx=20, pady=30)
        tk.Label(self.painel_bloqueado,
                 text="Area restrita.\nEntre com a senha para adicionar pecas,\ncadastrar produtos ou alterar precos.",
                 font=negrito, bg=self.cor_alerta_bg, fg=self.cor_alerta_fg).pack(pady=(0, 14))
        self._criar_botao_acessivel(self.painel_bloqueado, "Entrar como Proprietario",
                                    self._alternar_sessao_proprietario, destaque=True).pack()

        # Menu proprio de abas: 5 botoes de mesma largura ocupando a linha inteira
        self.area_admin = tk.Frame(admin, bg=self.bg_card)
        barra_abas = tk.Frame(self.area_admin, bg=self.bg_card)
        barra_abas.pack(fill="x", pady=(0, 4))
        estilo = ttk.Style(self)
        estilo.layout("SemAbas.TNotebook.Tab", [])
        self.abas_admin = ttk.Notebook(self.area_admin, style="SemAbas.TNotebook")
        self.abas_admin.pack(fill="both", expand=True)
        botoes_abas = []

        def destacar_aba(indice):
            for i, botao in enumerate(botoes_abas):
                ativo = i == indice
                botao.configure(bg=self.cor_primaria if ativo else "#E2E8F0",
                                fg="#FFFFFF" if ativo else self.fg_texto)

        def abrir_aba(indice):
            self.abas_admin.select(indice)
            destacar_aba(indice)

        titulos = ("ENTRADA\nPEÇAS", "CADASTRAR\nPRODUTO", "ALTERAR\nPREÇO",
                   "EXCLUIR\nPRODUTO", "ALTERAR\nSENHA")
        for i, titulo in enumerate(titulos):
            botao = tk.Button(barra_abas, text=titulo, command=lambda n=i: abrir_aba(n),
                              font=("Segoe UI", self.tamanho_fonte - 2, "bold"),
                              relief="solid", bd=1, padx=2, pady=4, cursor="hand2")
            botao.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 2, 0))
            barra_abas.columnconfigure(i, weight=1, uniform="abas")
            botoes_abas.append(botao)
        destacar_aba(0)

        def nova_aba(titulo):
            aba = tk.Frame(self.abas_admin, bg=self.bg_card, padx=12, pady=6)
            self.abas_admin.add(aba, text=titulo)
            return aba

        aba = nova_aba("Entrada")
        self.combo_produto_entrada = BuscaProduto(aba, self)
        self.combo_produto_entrada.pack(fill="x")
        self.entrada_qtd_entrada = campo(aba, "Quantidade recebida:")
        self.entrada_obs_entrada = campo(aba, "Observacao:")
        self.entrada_obs_entrada.insert(0, "Compra / reposicao")
        self._criar_botao_acessivel(aba, "Adicionar ao Estoque", self._acao_entrada_estoque,
                                    destaque=True).pack(fill="x", pady=(12, 0))

        aba = nova_aba("Cadastrar")
        self.cad_codigo = campo(aba, "Codigo (ex.: COD-010):")
        self.cad_nome = campo(aba, "Nome / especificacao:")
        self.cad_preco = campo(aba, "Preco unitario (R$):")
        self.cad_estoque_ini = campo(aba, "Estoque inicial:")
        self.cad_estoque_min = campo(aba, "Estoque minimo:")
        self._criar_botao_acessivel(aba, "Salvar Novo Produto", self._acao_salvar_produto,
                                    destaque=True).pack(fill="x", pady=(8, 0))

        aba = nova_aba("Preco")
        self.combo_produto_preco = BuscaProduto(aba, self, self._ao_selecionar_produto_preco)
        self.combo_produto_preco.pack(fill="x")
        self.entrada_novo_preco = campo(aba, "Novo preco (R$):")
        self.entrada_novo_min = campo(aba, "Estoque minimo:")
        self._criar_botao_acessivel(aba, "Salvar Alteracao", self._acao_atualizar_preco,
                                    destaque=True).pack(fill="x", pady=(12, 0))

        aba = nova_aba("Excluir")
        self.busca_excluir = BuscaProduto(aba, self, linhas=5)
        self.busca_excluir.pack(fill="x")
        tk.Label(aba, text="[!] A exclusao remove o produto e seu estoque do cadastro.",
                 font=negrito, bg=self.cor_alerta_bg, fg=self.cor_alerta_fg,
                 wraplength=440).pack(fill="x", pady=(10, 0), ipady=4)
        self._criar_botao_acessivel(aba, "Excluir Produto", self._acao_excluir_produto,
                                    destaque=True).pack(fill="x", pady=(12, 0))

        aba = nova_aba("Senha")
        self.senha_atual = campo(aba, "Senha atual:")
        self.senha_nova = campo(aba, "Nova senha (minimo 6 caracteres):")
        self.senha_confirma = campo(aba, "Confirme a nova senha:")
        for e in (self.senha_atual, self.senha_nova, self.senha_confirma):
            e.configure(show="*")
        self._criar_botao_acessivel(aba, "Alterar Senha", self._acao_alterar_senha,
                                    destaque=True).pack(fill="x", pady=(12, 0))
        return frame

    @staticmethod
    def _formatar_reais(valor):
        return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")

    def _atualizar_total_venda(self, _event=None):
        """Mostra preco x quantidade antes da confirmacao da venda."""
        # Os campos ainda nao existem enquanto a tela esta sendo montada
        if not hasattr(self, "lbl_total_venda"):
            return
        busca = self.combo_produto_mov
        produto = next((p for p in busca.produtos if p[0] == busca.codigo), None)
        texto_qtd = self.entrada_qtd_mov.get().strip()
        texto, bg, fg = "TOTAL: R$ 0,00", self.cor_ok_bg, self.cor_ok_fg
        if produto:
            preco, estoque = produto[2], produto[3]
            try:
                quantidade = int(texto_qtd) if texto_qtd else 0
            except ValueError:
                quantidade = -1
            if quantidade < 0:
                texto, bg, fg = "[ERRO] Quantidade invalida", self.cor_erro_bg, self.cor_erro_fg
            elif quantidade > estoque:
                texto, bg, fg = (f"[!] Estoque insuficiente: {estoque} un.",
                                 self.cor_erro_bg, self.cor_erro_fg)
            else:
                texto = (f"TOTAL: {quantidade} x {self._formatar_reais(preco)} = "
                         f"{self._formatar_reais(quantidade * preco)}")
        self.lbl_total_venda.configure(text=texto, bg=bg, fg=fg)

    def _atualizar_painel_admin(self):
        if self.seguranca.esta_autenticado_admin():
            self.painel_bloqueado.pack_forget()
            self.area_admin.pack(fill="both", expand=True)
        else:
            self._limpar_campos_senha()
            self.area_admin.pack_forget()
            self.painel_bloqueado.pack(fill="x")

    def _ao_selecionar_produto_preco(self, _event=None):
        """Preenche preco e estoque minimo do produto marcado na busca."""
        self.entrada_novo_preco.delete(0, "end")
        self.entrada_novo_min.delete(0, "end")
        codigo = self.combo_produto_preco.codigo
        for cod, _, preco, _, est_min in self.repo.listar_produtos():
            if cod == codigo:
                self.entrada_novo_preco.insert(0, f"{preco:.2f}")
                self.entrada_novo_min.insert(0, str(est_min))
                break

    def sincronizar_combos_tela2(self):
        for busca in (self.combo_produto_mov, self.combo_produto_entrada, self.combo_produto_preco):
            busca.atualizar(self.produto_selecionado)
        # Na exclusao nada vem marcado automaticamente a partir de outras telas
        self.busca_excluir.atualizar(None)
        self._atualizar_total_venda()

    def _set_feedback_tela2(self, mensagem, tipo="ok"):
        if tipo == "erro":
            self.lbl_feedback_tela2.configure(text=f"[ERRO] {mensagem}", bg=self.cor_erro_bg, fg=self.cor_erro_fg)
        elif tipo == "alerta":
            self.lbl_feedback_tela2.configure(text=f"[!] {mensagem}", bg=self.cor_alerta_bg, fg=self.cor_alerta_fg)
        else:
            self.lbl_feedback_tela2.configure(text=f"[OK] {mensagem}", bg=self.cor_ok_bg, fg=self.cor_ok_fg)
        self.ultimo_status_msg = mensagem
        self.ultimo_status_tipo = tipo

    def _movimentar(self, combo, entrada_qtd, entrada_obs, tipo):
        selecao = combo.get()
        if " - " not in selecao:
            self._set_feedback_tela2("Selecione um produto na lista.", tipo="erro")
            return
        try:
            quantidade = int(entrada_qtd.get().strip())
        except ValueError:
            self._set_feedback_tela2("A quantidade deve ser um numero inteiro.", tipo="erro")
            return
        codigo = selecao.split(" - ", 1)[0]
        ok, msg = self.repo.registrar_movimentacao(codigo, tipo, quantidade, entrada_obs.get())
        if not ok:
            self._set_feedback_tela2(msg, tipo="erro")
            return
        self._set_feedback_tela2(msg, tipo="alerta" if "ESTOQUE MINIMO ATINGIDO" in msg else "ok")
        entrada_qtd.delete(0, "end")
        self.produto_selecionado = codigo
        self.sincronizar_combos_tela2()

    def _acao_confirmar_movimentacao(self):
        self._movimentar(self.combo_produto_mov, self.entrada_qtd_mov, self.entrada_obs_mov, "SAIDA")

    def _acao_entrada_estoque(self):
        self._movimentar(self.combo_produto_entrada, self.entrada_qtd_entrada,
                         self.entrada_obs_entrada, "ENTRADA")

    def _acao_atualizar_preco(self):
        if not self.seguranca.esta_autenticado_admin():
            self._set_feedback_tela2(
                "Acesso negado (RNF01): clique em 'Entrar Proprietario' no topo para alterar precos.",
                tipo="erro",
            )
            return

        selecao = self.combo_produto_preco.get().strip()
        if " - " not in selecao:
            self._set_feedback_tela2("Selecione um produto cadastrado na lista de reajuste.", tipo="erro")
            return
        codigo = selecao.split(" - ", 1)[0].strip().upper()

        try:
            novo_preco = float(self.entrada_novo_preco.get().strip().replace(",", "."))
            novo_min = int(self.entrada_novo_min.get().strip())
        except ValueError:
            self._set_feedback_tela2(
                "Informe um preco valido (ex.: 0.65) e um estoque minimo inteiro (ex.: 200).",
                tipo="erro",
            )
            return

        ok, msg = self.repo.atualizar_preco_e_minimo(codigo, novo_preco, novo_min)
        if not ok:
            self._set_feedback_tela2(msg, tipo="erro")
            return

        self._set_feedback_tela2(msg, tipo="ok")
        self.produto_selecionado = codigo
        self.sincronizar_combos_tela2()

    def _acao_excluir_produto(self):
        codigo = self.busca_excluir.codigo
        if not codigo:
            self._set_feedback_tela2("Busque e clique no produto que deseja excluir.", tipo="erro")
            return
        produto = next((p for p in self.busca_excluir.produtos if p[0] == codigo), None)
        if not messagebox.askyesno(
                "Confirmar exclusao",
                f"Excluir {codigo} - {produto[1]}?\nEstoque atual: {produto[3]} un.\n\n"
                "Essa acao nao pode ser desfeita.",
                icon="warning", default="no", parent=self):
            return
        ok, msg = self.repo.excluir_produto(codigo)
        self._set_feedback_tela2(msg, tipo="ok" if ok else "erro")
        if ok:
            self.produto_selecionado = None
            for busca in (self.combo_produto_mov, self.combo_produto_entrada,
                          self.combo_produto_preco, self.busca_excluir):
                busca.codigo = None
                busca.var_busca.set("")
            self._ao_selecionar_produto_preco()
            self.sincronizar_combos_tela2()

    def _limpar_campos_senha(self):
        for e in (self.senha_atual, self.senha_nova, self.senha_confirma):
            e.delete(0, "end")

    def _acao_alterar_senha(self):
        ok, msg = self.repo.alterar_senha_proprietario(
            self.senha_atual.get(), self.senha_nova.get(), self.senha_confirma.get())
        self._set_feedback_tela2(msg, tipo="ok" if ok else "erro")
        if ok:
            self._limpar_campos_senha()

    def _acao_salvar_produto(self):
        if not self.seguranca.esta_autenticado_admin():
            self._set_feedback_tela2(
                "Acesso negado (RNF01): clique em 'Entrar Proprietario' no topo para liberar o cadastro de produtos.",
                tipo="erro",
            )
            return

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
        for e in (self.cad_codigo, self.cad_nome, self.cad_preco,
                  self.cad_estoque_ini, self.cad_estoque_min):
            e.delete(0, "end")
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
            acoes_t3, "Executar Backup Local (Admin)", self._acao_backup_local, destaque=False
        ).pack(side="right")

        return frame

    def _acao_backup_local(self):
        ok, msg = self.repo.executar_backup_local()
        self.ultimo_status_msg = msg
        self.ultimo_status_tipo = "ok" if ok else "erro"
        self.atualizar_tela3()
        self.mostrar_tela("tela3")

    def atualizar_tela3(self):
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
            sinal = {"ENTRADA": "+", "SAIDA": "-", "EXCLUSAO": "-"}.get(tipo, "")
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
        seguranca = GerenciadorSeguranca()
        repositorio = RepositorioEstoque(seguranca)
        app = AplicativoPrototipoEstoque(repositorio, seguranca)
        app.mainloop()
    except Exception as exc:
        print(f"Falha ao iniciar o prototipo local: {exc}")


if __name__ == "__main__":
    main()