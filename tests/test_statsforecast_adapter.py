import unittest
from whse.statsforecast_adapter import forecast_monthly

class StatsForecastAdapterTests(unittest.TestCase):
 def series(self,n=36):
  rows=[]
  for i in range(n):
   y=2020+i//12;m=i%12+1
   rows.append({'period':f'{y:04d}-{m:02d}','value':100+i*.5})
  return rows
 def test_reject_short_series_before_optional_import(self):
  with self.assertRaises(ValueError):forecast_monthly(self.series(12))
 def test_reject_gap(self):
  rows=self.series();rows.pop(12)
  with self.assertRaises(ValueError):forecast_monthly(rows)
 def test_reject_duplicate(self):
  rows=self.series();rows.append(rows[-1])
  with self.assertRaises(ValueError):forecast_monthly(rows)
 def test_reject_invalid_horizon(self):
  with self.assertRaises(ValueError):forecast_monthly(self.series(),0)

if __name__=='__main__':unittest.main()
