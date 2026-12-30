import unittest
from datetime import datetime, timedelta, timezone

import ayudas  # noqa: F401
from nucleo import avisos

AHORA = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)


def evento(clave="manual:1", horas=None, **extra):
    fecha = (AHORA + timedelta(hours=horas)).isoformat() if horas is not None else None
    base = {"clave": clave, "titulo": "Entrega AD", "modulo": "AD", "tipo": "entrega",
            "fecha": fecha, "hecho": False}
    base.update(extra)
    return base


class PruebasAvisos(unittest.TestCase):
    def calcular(self, eventos, avisados=None, ahora=AHORA):
        return avisos.calcular(eventos, avisados or {}, ahora, (24, 2))

    def test_no_avisa_si_falta_mas_de_24_horas(self):
        enviar, _ = self.calcular([evento(horas=30)])
        self.assertEqual(enviar, [])

    def test_avisa_a_las_24_horas(self):
        enviar, _ = self.calcular([evento(horas=23.5)])
        self.assertEqual([a["umbral"] for a in enviar], [24])

    def test_avisa_a_las_2_horas(self):
        enviar, _ = self.calcular([evento(horas=1.9)])
        self.assertEqual([a["umbral"] for a in enviar], [2])

    def test_no_repite_lo_ya_enviado(self):
        ev = evento(horas=23.5)
        enviar, avisados = self.calcular([ev])
        self.assertEqual(len(enviar), 1)
        enviar2, _ = self.calcular([ev], avisados)
        self.assertEqual(enviar2, [])

    def test_cada_umbral_avisa_una_vez(self):
        ev = evento(horas=23.5)
        _, avisados = self.calcular([ev])
        mas_tarde = AHORA + timedelta(hours=22)  # ahora faltan 1.5 h
        enviar, avisados = self.calcular([ev], avisados, mas_tarde)
        self.assertEqual([a["umbral"] for a in enviar], [2])
        enviar, _ = self.calcular([ev], avisados, mas_tarde + timedelta(minutes=5))
        self.assertEqual(enviar, [])

    def test_pc_apagado_avisa_solo_del_mas_urgente(self):
        enviar, avisados = self.calcular([evento(horas=1)])
        self.assertEqual(len(enviar), 1)
        self.assertEqual(enviar[0]["umbral"], 2)
        self.assertEqual(len(avisados), 2)  # el de 24 h queda como enviado, no se manda después

    def test_lo_vencido_no_avisa(self):
        enviar, _ = self.calcular([evento(horas=-3)])
        self.assertEqual(enviar, [])

    def test_sin_fecha_no_avisa(self):
        enviar, _ = self.calcular([evento(horas=None)])
        self.assertEqual(enviar, [])

    def test_lo_hecho_no_avisa(self):
        enviar, _ = self.calcular([evento(horas=1, hecho=True)])
        self.assertEqual(enviar, [])

    def test_los_apuntes_no_avisan(self):
        enviar, _ = self.calcular([evento(horas=1, tipo="apunte")])
        self.assertEqual(enviar, [])

    def test_si_cambia_la_fecha_vuelve_a_avisar(self):
        _, avisados = self.calcular([evento(horas=1)])
        enviar, _ = self.calcular([evento(horas=1.5)], avisados)
        self.assertEqual(len(enviar), 1)

    def test_olvida_avisos_antiguos(self):
        viejo = {"x|y|24": (AHORA - timedelta(days=40)).timestamp()}
        _, avisados = self.calcular([], viejo)
        self.assertEqual(avisados, {})

    def test_fecha_no_valida_se_ignora(self):
        enviar, _ = self.calcular([evento(horas=1, fecha="mañana")])
        self.assertEqual(enviar, [])

    def test_texto_del_aviso(self):
        enviar, _ = self.calcular([evento(horas=1.5)])
        titulo, texto = avisos.texto_aviso(enviar[0], AHORA)
        self.assertEqual(titulo, "Entrega AD")
        self.assertIn("Quedan 1 h", texto)
        self.assertIn("AD · entrega", texto)


if __name__ == "__main__":
    unittest.main()
