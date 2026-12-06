"""Testes unitarios e de integracao do MVP de controle de estoque."""
import os
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import prototipo as app_estoque


class BaseBanco(unittest.TestCase):
    """Cria um banco temporario para cada teste, sem tocar no banco do projeto."""

    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.pasta.cleanup)
        self.seg = app_estoque.GerenciadorSeguranca()
        self.repo = app_estoque.RepositorioEstoque(
            self.seg, os.path.join(self.pasta.name, "teste.db"))

    def entrar_admin(self):
        ok, msg = self.repo.configurar_senha_proprietario("dono", "senha123", "senha123")
        self.assertTrue(ok, msg)

    def produto(self, codigo):
        return next((p for p in self.repo.listar_produtos() if p[0] == codigo), None)


class TesteSeguranca(unittest.TestCase):
    """Testes unitarios da camada de seguranca."""

    def test_hash_e_verificacao(self):
        seg = app_estoque.GerenciadorSeguranca
        salt, hash_hex = seg.gerar_hash_senha("senha123")
        self.assertTrue(seg.verificar_senha("senha123", salt, hash_hex))
        self.assertFalse(seg.verificar_senha("errada", salt, hash_hex))
        self.assertFalse(seg.verificar_senha("senha123", "zz", hash_hex))

    def test_bloqueio_apos_tres_falhas(self):
        seg = app_estoque.GerenciadorSeguranca()
        for _ in range(3):
            seg.registrar_falha_login()
        self.assertGreater(seg.tempo_restante_bloqueio(), 0)

    def test_sessao(self):
        seg = app_estoque.GerenciadorSeguranca()
        seg.iniciar_sessao_admin("dono")
        self.assertTrue(seg.esta_autenticado_admin())
        seg.encerrar_sessao()
        self.assertFalse(seg.esta_autenticado_admin())


class TesteIntegracaoBanco(BaseBanco):
    """Testes de integracao entre regras de negocio e SQLite."""

    def test_venda_baixa_estoque(self):
        antes = self.produto("COD-002")[3]
        ok, _ = self.repo.registrar_movimentacao("COD-002", "SAIDA", 10, "")
        self.assertTrue(ok)
        self.assertEqual(self.produto("COD-002")[3], antes - 10)

    def test_venda_invalida(self):
        for codigo, tipo, qtd in (("COD-002", "SAIDA", 999999), ("COD-002", "SAIDA", 0),
                                  ("COD-002", "OUTRO", 1), ("", "SAIDA", 1),
                                  ("NAO-EXISTE", "SAIDA", 1)):
            self.assertFalse(self.repo.registrar_movimentacao(codigo, tipo, qtd, "")[0])

    def test_operacoes_restritas_sem_senha(self):
        self.assertFalse(self.repo.registrar_movimentacao("COD-002", "ENTRADA", 1, "")[0])
        self.assertFalse(self.repo.cadastrar_produto("X", "Y", 1, 1, 1)[0])
        self.assertFalse(self.repo.atualizar_preco_e_minimo("COD-002", 1, 1)[0])
        self.assertFalse(self.repo.excluir_produto("COD-002")[0])
        self.assertFalse(self.repo.executar_backup_local()[0])
        self.assertFalse(self.repo.alterar_senha_proprietario("a", "b", "b")[0])

    def test_cadastro_preco_entrada_e_exclusao(self):
        self.entrar_admin()
        self.assertTrue(self.repo.cadastrar_produto("cod-100", "Prego", 0.1, 5, 1)[0])
        self.assertFalse(self.repo.cadastrar_produto("COD-100", "Prego", 0.1, 5, 1)[0])
        self.assertTrue(self.repo.atualizar_preco_e_minimo("COD-100", 0.5, 2)[0])
        self.assertTrue(self.repo.registrar_movimentacao("COD-100", "ENTRADA", 5, "")[0])
        self.assertEqual(self.produto("COD-100")[2:], (0.5, 10, 2))
        self.assertTrue(self.repo.excluir_produto("COD-100")[0])
        self.assertIsNone(self.produto("COD-100"))
        self.assertFalse(self.repo.excluir_produto("COD-100")[0])

    def test_validacoes_de_cadastro(self):
        self.entrar_admin()
        self.assertFalse(self.repo.cadastrar_produto("", "", 1, 1, 1)[0])
        self.assertFalse(self.repo.cadastrar_produto("A" * 30, "Y", 1, 1, 1)[0])
        self.assertFalse(self.repo.cadastrar_produto("A", "Y", -1, 1, 1)[0])
        self.assertFalse(self.repo.cadastrar_produto("A", "Y", 1, -1, 1)[0])
        self.assertFalse(self.repo.atualizar_preco_e_minimo("COD-002", -1, 1)[0])
        self.assertFalse(self.repo.atualizar_preco_e_minimo("COD-002", 1, -1)[0])
        self.assertFalse(self.repo.atualizar_preco_e_minimo("NAO", 1, 1)[0])

    def test_login_e_troca_de_senha(self):
        self.assertFalse(self.repo.autenticar_proprietario("x")[0])
        self.assertFalse(self.repo.configurar_senha_proprietario("dono", "123", "123")[0])
        self.assertFalse(self.repo.configurar_senha_proprietario("dono", "senha123", "outra1")[0])
        self.entrar_admin()
        self.assertFalse(self.repo.alterar_senha_proprietario("errada", "nova123", "nova123")[0])
        self.assertFalse(self.repo.alterar_senha_proprietario("senha123", "1", "1")[0])
        self.assertTrue(self.repo.alterar_senha_proprietario("senha123", "nova123", "nova123")[0])
        self.seg.encerrar_sessao()
        self.assertFalse(self.repo.autenticar_proprietario("senha123")[0])
        self.assertTrue(self.repo.autenticar_proprietario("nova123")[0])

    def test_busca_em_qualquer_ordem(self):
        codigos = [p[0] for p in self.repo.listar_produtos("sextavado parafuso")]
        self.assertEqual(codigos, ["COD-001"])
        for p in self.repo.listar_produtos(apenas_alerta=True):
            self.assertLessEqual(p[3], p[4])

    def test_texto_malicioso_na_busca(self):
        self.assertEqual(self.repo.listar_produtos("' OR 1=1 --"), [])
        self.assertTrue(self.repo.listar_produtos())

    def test_backup_e_historico(self):
        self.entrar_admin()
        self.assertTrue(self.repo.executar_backup_local()[0])
        alertas, historico = self.repo.listar_alertas_e_historico()
        self.assertTrue(alertas and historico)


class TesteIntegracaoInterface(BaseBanco):
    """Testes de integracao entre a interface Tkinter e o banco."""

    def setUp(self):
        super().setUp()
        try:
            self.app = app_estoque.AplicativoPrototipoEstoque(self.repo, self.seg)
        except tk.TclError as erro:
            self.skipTest(f"Sem ambiente grafico: {erro}")
        self.app.withdraw()
        self.addCleanup(self.app.destroy)

    def admin_na_tela2(self):
        self.entrar_admin()
        self.app.atualizar_estado_sessao_ui()
        self.app.mostrar_tela("tela2")

    def preencher(self, campo, valor):
        campo.delete(0, "end")
        campo.insert(0, valor)

    def test_consulta_leva_para_venda(self):
        self.app.var_busca.set("arruela")
        self.app.atualizar_tabela_tela1()
        self.app._vender_selecionado()
        self.assertEqual(self.app.combo_produto_mov.codigo, "COD-002")
        self.preencher(self.app.entrada_qtd_mov, "10")
        self.app._atualizar_total_venda()
        self.assertIn("TOTAL: 10", self.app.lbl_total_venda.cget("text"))
        self.app._acao_confirmar_movimentacao()
        self.assertEqual(self.produto("COD-002")[3], 840)
        self.app._limpar_filtro_tela1()

    def test_avisos_de_quantidade(self):
        self.app.mostrar_tela("tela2")
        self.app.combo_produto_mov.escolher("COD-002")
        for valor, trecho in (("abc", "invalida"), ("999999", "insuficiente")):
            self.preencher(self.app.entrada_qtd_mov, valor)
            self.app._atualizar_total_venda()
            self.assertIn(trecho, self.app.lbl_total_venda.cget("text"))
        self.app._acao_confirmar_movimentacao()
        self.assertEqual(self.app.ultimo_status_tipo, "erro")

    def test_area_administrativa(self):
        self.admin_na_tela2()
        for campo, valor in ((self.app.cad_codigo, "COD-200"), (self.app.cad_nome, "Prego"),
                             (self.app.cad_preco, "0,50"), (self.app.cad_estoque_ini, "10"),
                             (self.app.cad_estoque_min, "2")):
            self.preencher(campo, valor)
        self.app._acao_salvar_produto()
        self.app.combo_produto_entrada.escolher("COD-200")
        self.preencher(self.app.entrada_qtd_entrada, "5")
        self.app._acao_entrada_estoque()
        self.app.combo_produto_preco.escolher("COD-200")
        self.preencher(self.app.entrada_novo_preco, "0,75")
        self.app._acao_atualizar_preco()
        self.assertEqual(self.produto("COD-200")[2:4], (0.75, 15))
        self.app.busca_excluir.escolher("COD-200")
        with patch.object(app_estoque.messagebox, "askyesno", return_value=True):
            self.app._acao_excluir_produto()
        self.assertIsNone(self.produto("COD-200"))

    def test_senha_backup_telas_e_fonte(self):
        self.admin_na_tela2()
        for campo, valor in ((self.app.senha_atual, "senha123"), (self.app.senha_nova, "nova123"),
                             (self.app.senha_confirma, "nova123")):
            self.preencher(campo, valor)
        self.app._acao_alterar_senha()
        self.assertEqual(self.app.ultimo_status_tipo, "ok")
        self.app._acao_backup_local()
        self.app.alterar_tamanho_fonte(1)
        for tela in ("tela1", "tela2", "tela3"):
            self.app.mostrar_tela(tela)
        self.app._alternar_sessao_proprietario()
        self.assertFalse(self.seg.esta_autenticado_admin())


if __name__ == "__main__":
    unittest.main(verbosity=2)