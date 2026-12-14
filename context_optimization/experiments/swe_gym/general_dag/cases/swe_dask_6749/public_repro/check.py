import json
import numpy as np
import dask.array as da
rng=np.random.RandomState(7)
a=rng.normal(size=(20,5))
checks=[]
for columns in (None,3):
    b=rng.normal(size=(20,)) if columns is None else rng.normal(size=(20,columns))
    ad=da.from_array(a,chunks=(10,5))
    bd=da.from_array(b,chunks=(10,)) if columns is None else da.from_array(b,chunks=(10,columns))
    x,residuals,rank,s=da.linalg.lstsq(ad,bd)
    x,residuals=x.compute(),residuals.compute()
    expected=np.linalg.lstsq(a,b,rcond=None)
    shape_ok=residuals.shape==expected[1].shape
    checks.append({'b_dimensions':b.ndim,'coefficient_shape':list(x.shape),'residual_shape':list(residuals.shape),'expected_residual_shape':list(expected[1].shape),'passed':bool(shape_ok and np.allclose(x,expected[0]) and np.allclose(residuals,expected[1]))})
print('ISSUE_CHECK '+json.dumps({'passed':all(c['passed'] for c in checks),'checks':checks}))
