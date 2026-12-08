"""Pruebas de la construcción del JSON de Chart.js (sin llamar a Claude)."""

import unittest

from app.agents.viz_agent import build_chart
from app.schemas import QueryResult, VizSpec

CATEGORIES = QueryResult(
    columns=["categoria", "ingresos", "utilidad", "margen_pct"],
    column_types=["texto", "numero", "numero", "numero"],
    rows=[["Electrónica", 23_974_284.17, 4_150_000.0, 17.3], ["Ropa", 4_363_529.38, 2_050_000.0, 47.0],
          ["Hogar", 10_800_000.0, 3_300_000.0, 30.6]],
    truncated=False,
)


def spec(chart_type="bar", label="categoria", values=("ingresos",)):
    return VizSpec(chart_type=chart_type, title="t", label_column=label, value_columns=list(values), summary="s")


class BuildChart(unittest.TestCase):
    def test_bar_uses_real_values(self):
        kind, config = build_chart(spec(), CATEGORIES)
        self.assertEqual(kind, "bar")
        self.assertEqual(config["data"]["labels"], ["Electrónica", "Ropa", "Hogar"])
        self.assertEqual(config["data"]["datasets"][0]["data"][0], 23_974_284.17)

    def test_incomparable_scales_do_not_share_an_axis(self):
        _, config = build_chart(spec(values=("ingresos", "margen_pct")), CATEGORIES)
        self.assertEqual([d["label"] for d in config["data"]["datasets"]], ["Ingresos"])

    def test_comparable_scales_are_kept(self):
        _, config = build_chart(spec(values=("ingresos", "utilidad")), CATEGORIES)
        self.assertEqual(len(config["data"]["datasets"]), 2)

    def test_unknown_or_text_columns_fall_back_to_table(self):
        self.assertEqual(build_chart(spec(values=("no_existe",)), CATEGORIES)[0], "table")
        self.assertEqual(build_chart(spec(label="no_existe"), CATEGORIES)[0], "table")
        self.assertEqual(build_chart(spec(values=("categoria",)), CATEGORIES)[0], "table")

    def test_pie_with_too_many_slices_becomes_bar(self):
        many = QueryResult(columns=["c", "v"], column_types=["texto", "numero"],
                           rows=[[f"c{i}", i + 1] for i in range(12)], truncated=False)
        self.assertEqual(build_chart(spec("pie", "c", ("v",)), many)[0], "bar")


if __name__ == "__main__":
    unittest.main()
