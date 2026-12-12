import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import main
from app.providers.tsetmc import TsetmcError, TsetmcProvider


class TsetmcClientTypeTests(unittest.TestCase):
    def test_maps_individual_and_legal_client_totals(self):
        payload = {
            "clientType": {
                "buy_I_Volume": 100, "buy_I_Value": 3000, "buy_I_Count": 3,
                "sell_I_Volume": 40, "sell_I_Value": 1000, "sell_I_Count": 2,
                "buy_N_Volume": 50, "buy_N_Value": 1500, "buy_N_Count": 1,
                "sell_N_Volume": 80, "sell_N_Value": 2400, "sell_N_Count": 2,
            }
        }
        provider = TsetmcProvider()
        with patch.object(provider, "_get_json", return_value=payload):
            result = provider.get_client_type_history("12345", "20261212")

        self.assertEqual(result["individual"]["buy_volume"], 100)
        self.assertEqual(result["individual"]["buy_count"], 3)
        self.assertEqual(result["legal"]["sell_value_rial"], 2400)

    def test_rejects_invalid_date(self):
        with self.assertRaises(TsetmcError):
            TsetmcProvider().get_client_type_history("12345", "20261340")

    def test_rejects_missing_client_type_fields(self):
        provider = TsetmcProvider()
        with patch.object(provider, "_get_json", return_value={"clientType": {}}):
            with self.assertRaises(TsetmcError):
                provider.get_client_type_history("12345", "20261212")


class FlowCheckEndpointTests(unittest.TestCase):
    def test_calculates_daily_real_buyer_strength_and_net_flow(self):
        result_data = {
            "symbol": "نماد",
            "name": "شرکت نمونه",
            "ins_code": "12345",
            "date": "20261212",
            "source": "TSETMC ClientType history",
            "individual": {
                "buy_volume": 100, "buy_value_rial": 3000, "buy_count": 3,
                "sell_volume": 40, "sell_value_rial": 1000, "sell_count": 2,
            },
            "legal": {
                "buy_volume": 50, "buy_value_rial": 1500, "buy_count": 1,
                "sell_volume": 80, "sell_value_rial": 2400, "sell_count": 2,
            },
        }
        with patch.object(main.settings, "tsetmc_enabled", True), patch.object(
            main.TsetmcProvider, "get_client_type", return_value=result_data
        ):
            result = main.flow_check("نماد", "20261212")

        self.assertEqual(
            result["individual"]["buyer_to_seller_average_value_ratio"], 2
        )
        self.assertEqual(result["individual"]["net_money_flow_rial"], 2000)
        self.assertEqual(result["individual"]["net_money_flow_toman"], 200)
        self.assertEqual(result["signals_created"], 0)
        self.assertFalse(result["trading_enabled"])

    def test_endpoint_stays_disabled_when_tsetmc_is_disabled(self):
        with patch.object(main.settings, "tsetmc_enabled", False):
            with self.assertRaises(HTTPException) as context:
                main.flow_check("نماد", "20261212")
        self.assertEqual(context.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
