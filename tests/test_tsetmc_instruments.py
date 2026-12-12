import unittest
from unittest.mock import patch

from app.providers.tsetmc import TsetmcProvider


class TsetmcInstrumentMappingTests(unittest.TestCase):
    def test_market_watch_yval_is_mapped_to_asset_type(self):
        rows = [
            {"insCode": "1001", "lva": "نماد۱", "lvc": "شرکت یک",
             "pdv": 1000, "pcl": 990, "qtj": 100, "ztt": 10, "qtc": 99000,
             "yVal": 303},
            {"insCode": "1002", "lva": "صندوق۱", "lvc": "صندوق یک",
             "pdv": 2000, "pcl": 1990, "qtj": 200, "ztt": 20, "qtc": 398000,
             "yVal": 302},
            {"insCode": "1003", "lva": "نامشخص", "lvc": "نامشخص",
             "pdv": 3000, "pcl": 2990, "qtj": 300, "ztt": 30, "qtc": 897000},
        ]
        with patch.object(TsetmcProvider, "_get_json",
                          return_value={"marketwatch": rows}):
            instruments = TsetmcProvider().get_symbols()

        self.assertEqual(instruments[0]["instrument_type"], "common_stock")
        self.assertEqual(instruments[0]["asset_type_code"], 303)
        self.assertEqual(instruments[1]["instrument_type"], "fund_unit")
        self.assertEqual(instruments[2]["instrument_type"], "unclassified")


if __name__ == "__main__":
    unittest.main()
