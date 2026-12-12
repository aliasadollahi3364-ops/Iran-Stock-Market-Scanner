import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.flow_analysis import analyze_investor_flow
from app import main
from app.providers.tsetmc import TsetmcError, TsetmcProvider


def make_rows(count=5, buy_value=1500, sell_value=1000, buy_count=3, sell_count=2):
    return [
        {
            "date": f"202612{day:02d}",
            "individual": {
                "buy_value_rial": buy_value,
                "sell_value_rial": sell_value,
                "buy_count": buy_count,
                "sell_count": sell_count,
            },
        }
        for day in range(1, count + 1)
    ]


class InvestorFlowAnalysisTests(unittest.TestCase):
    def test_calculates_five_session_flow_and_buyer_strength(self):
        result = analyze_investor_flow(make_rows())
        self.assertEqual(result["status"], "analyzed")
        self.assertEqual(result["valid_sessions"], 5)
        self.assertEqual(result["real_money_flow_score"], 12)
        self.assertEqual(result["buyer_strength_score"], 6)
        self.assertEqual(result["net_money_flow_rial"], 2500)

    def test_refuses_to_score_fewer_than_five_sessions(self):
        result = analyze_investor_flow(make_rows(4))
        self.assertEqual(result["status"], "insufficient_data")
        self.assertIsNone(result["real_money_flow_score"])

    def test_refuses_zero_buyer_seller_counts(self):
        result = analyze_investor_flow(make_rows(buy_count=0))
        self.assertEqual(result["status"], "insufficient_data")

    def test_deduplicates_dates_and_ignores_malformed_rows(self):
        rows = make_rows()
        rows.append(rows[0])
        rows.append({"date": "20261206", "individual": {}})
        result = analyze_investor_flow(rows)
        self.assertEqual(result["valid_sessions"], 5)


class ClientTypeSeriesTests(unittest.TestCase):
    def test_maps_and_limits_full_history(self):
        def row(date):
            return {
                "recDate": date,
                "buy_I_Volume": 100, "buy_I_Value": 3000, "buy_I_Count": 3,
                "sell_I_Volume": 40, "sell_I_Value": 1000, "sell_I_Count": 2,
                "buy_N_Volume": 50, "buy_N_Value": 1500, "buy_N_Count": 1,
                "sell_N_Volume": 80, "sell_N_Value": 2400, "sell_N_Count": 2,
            }
        payload = {"clientType": [row(f"202612{day:02d}") for day in range(1, 9)]}
        provider = TsetmcProvider()
        with patch.object(provider, "_get_json", return_value=payload):
            result = provider.get_client_type_series("12345", 5)
        self.assertEqual(len(result), 5)
        self.assertEqual(result[0]["date"], "20261204")
        self.assertEqual(result[-1]["individual"]["buy_value_rial"], 3000)

    def test_rejects_history_with_fewer_than_five_valid_sessions(self):
        provider = TsetmcProvider()
        with patch.object(provider, "_get_json", return_value={"clientType": []}):
            with self.assertRaises(TsetmcError):
                provider.get_client_type_series("12345", 20)


class FlowHistoryEndpointTests(unittest.TestCase):
    def test_returns_flow_subscores_without_creating_signals(self):
        data = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "ins_code": "12345",
            "sessions_count": 5,
            "source": "TSETMC ClientType history",
            "history": make_rows(),
        }
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_client_type_history_for_symbol", return_value=data
        ):
            result = main.flow_history_check("نماد", 5)
        self.assertEqual(result["real_money_flow_score"], 12)
        self.assertEqual(result["buyer_strength_score"], 6)
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_disabled_provider_returns_503(self):
        with patch.object(main.settings, "tsetmc_enabled", False):
            with self.assertRaises(HTTPException) as context:
                main.flow_history_check("نماد", 5)
        self.assertEqual(context.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
