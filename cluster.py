"""Emit a Docker Compose manifest on each host. Does not contact providers or launch resources."""
import argparse,json,os,math
from pathlib import Path
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--width',type=int,default=8,choices=range(1,65))
    p.add_argument('--hosts',type=int,default=1)
    p.add_argument('--host',type=int,default=0)
    p.add_argument('--gpus',type=int,default=0,help='Number of CUDA devices on this host')
    p.add_argument('--pilot',action='store_true',help='Only cameras 24 and 25, one host')
    p.add_argument('--shared',type=Path,default=Path('exchange'))
    p.add_argument('--local',type=Path,default=Path('persistent'))
    p.add_argument('--origin',help='Optional HTTPS origin behind your authenticating reverse proxy')
    a=p.parse_args()
    n=sum(not c.get('external') for c in json.loads(Path('site/dist/cameras.json').read_text()))
    if a.pilot:a.width=2
    groups=math.ceil(n/a.width)
    if not 0<=a.host<a.hosts<=groups or a.gpus<0 or (a.pilot and a.hosts!=1):p.error('Check host and GPU indices')
    for f in [a.shared,a.local]:f.mkdir(parents=True,exist_ok=True)
    devices='gpu' if a.gpus else 'cpu'
    user=f'{os.getuid()}:{os.getgid()}'
    common=dict(build=dict(context='.',args=dict(DEVICE=devices)),image='bandung-monitor:'+devices,
        restart='unless-stopped',init=True,stop_grace_period='30s',user=user,read_only=True,
        cap_drop=['ALL'],security_opt=['no-new-privileges:true'],tmpfs=['/tmp:rw,nosuid,nodev,size=1g'],
        logging=dict(driver='json-file',options={'max-size':'10m','max-file':'3'}),
        volumes=[str(a.shared.resolve())+':/exchange',str(a.local.resolve())+':/state'])
    args=['--width',str(a.width),'--shared','/exchange','--local','/state']
    services={}
    if a.host==0:
        command=['hub','--bind','0.0.0.0',*args]
        if a.origin:command.extend(['--origin',a.origin])
        services['dashboard']=dict(common,command=command,ports=['127.0.0.1:8787:8787'])
    for index,g in enumerate([12] if a.pilot else range(a.host,groups,a.hosts)):
        command=['worker','--group',str(g),'--seed','server-lines.json',*args]
        service=dict(common,command=command)
        if a.gpus:
            command.append('--gpu')
            service['deploy']={'resources':{'reservations':{'devices':[dict(driver='nvidia',device_ids=[str(index%a.gpus)],capabilities=['gpu'])]}}}
        services['worker-'+str(g)]=service
    print(json.dumps(dict(name='bandung-pilot' if a.pilot else 'bandung',services=services),indent=2))
if __name__=='__main__':main()
