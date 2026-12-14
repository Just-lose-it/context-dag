import json
import torch
from monai.losses.ssim_loss import SSIMLoss
torch.manual_seed(7)
checks=[]
for dims,batch,channels in ((2,1,1),(3,1,1),(2,3,1),(3,3,3)):
    try:
        shape=(batch,channels)+(16,)*dims
        x=torch.rand(shape)
        y=torch.rand(shape,requires_grad=True)
        loss=SSIMLoss(spatial_dims=dims)(x,y,torch.tensor([1.0]))
        requires_grad=bool(loss.requires_grad)
        scalar=loss.numel()==1
        if requires_grad and scalar:loss.backward()
        gradient_valid=y.grad is not None and bool(torch.isfinite(y.grad).all())
        checks.append({'spatial_dims':dims,'batch':batch,'channels':channels,'scalar_loss':scalar,'loss_requires_grad':requires_grad,'finite_input_gradient':gradient_valid,'passed':requires_grad and scalar and gradient_valid})
    except Exception as exc:
        checks.append({'spatial_dims':dims,'batch':batch,'channels':channels,'passed':False,'error':type(exc).__name__+': '+str(exc)})
print('ISSUE_CHECK '+json.dumps({'passed':all(c['passed'] for c in checks),'checks':checks}))
