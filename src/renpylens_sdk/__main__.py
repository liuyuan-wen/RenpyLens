"""Create, test, inspect and develop plugins against the running RenpyLens."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from .developer import create_plugin, check_plugin, validate_manifest, package_plugin
from .codegen import plugin_python, plugin_typescript
from .contracts import ServiceError


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    create=commands.add_parser('create')
    create.add_argument('directory',type=Path)
    create.add_argument('--id',required=True)
    create.add_argument('--template',choices=('command','application','text','translator','service','background','web'),default='command')
    create.add_argument('--service',help='Canonical contract to implement with the service template')
    check=commands.add_parser('check');check.add_argument('directory',type=Path)
    package=commands.add_parser('package');package.add_argument('directory',type=Path)
    package.add_argument('output',type=Path)
    types=commands.add_parser('types');types.add_argument('directory',type=Path)
    types.add_argument('--language', choices=('python','typescript','all'), default='all')
    types.add_argument('--output', type=Path)
    test=commands.add_parser('test');test.add_argument('directory',type=Path)
    doctor=commands.add_parser('doctor');doctor.add_argument('directory',type=Path);doctor.add_argument('--config-dir',type=Path)
    inspect=commands.add_parser('inspect');inspect.add_argument('service',nargs='?');inspect.add_argument('--offline',action='store_true');inspect.add_argument('--all',action='store_true');inspect.add_argument('--config-dir',type=Path)
    dev=commands.add_parser('dev');dev.add_argument('directory',type=Path);dev.add_argument('--config-dir',type=Path);dev.add_argument('--replace',action='store_true');dev.add_argument('--watch',action='store_true')
    args=parser.parse_args()
    try:
        if args.command=='create': create_plugin(args.directory,args.id,args.template,service=args.service)
        elif args.command=='check': check_plugin(args.directory)
        elif args.command=='package': package_plugin(args.directory,args.output)
        elif args.command=='dev':
            from .development import develop
            develop(args.directory,config_dir=args.config_dir,replace=args.replace,watch=args.watch)
            return
        elif args.command=='test':
            check_plugin(args.directory)
            environment=os.environ.copy()
            environment['PYTHONPATH']=os.pathsep.join([str(Path(__file__).resolve().parent.parent),str(args.directory.resolve()/'vendor'),environment.get('PYTHONPATH','')])
            result=subprocess.run([sys.executable,'-m','unittest','discover','-s','.','-p','test*.py','-v'],cwd=args.directory,env=environment)
            if result.returncode:parser.exit(result.returncode)
        elif args.command in ('inspect','doctor'):
            from .authoring_services import CATALOG, SERVICES
            from .development import DevelopmentClient
            if args.command=='inspect' and args.offline:
                description={'catalog':CATALOG,'services':{}}
            else:
                with DevelopmentClient(args.config_dir) as client:description=client.call('inspect')
            if args.command=='inspect':
                catalog = {**CATALOG['services'], **{
                    name: info for name, info in description['catalog']['services'].items()
                    if name not in CATALOG['services'] and info.get('custom') is True
                }}
                contracts = description.get('contracts', {})
                description['catalog'] = {**CATALOG, 'services': {
                    name: {**info, 'contract': SERVICES.get(name, contracts.get(name))}
                    for name, info in catalog.items()
                    if (args.all or info.get('audience') == 'business') and (not args.service or args.service == name)
                }}
                for key in ('contracts', 'services', 'provider_versions'):
                    if key in description:
                        description[key] = {
                            name: SERVICES.get(name, value) if key == 'contracts' else value
                            for name, value in description[key].items() if name in catalog
                        }
                print(json.dumps(description,ensure_ascii=False,indent=2));return
            manifest=check_plugin(args.directory)
            from .versions import version_matches
            if manifest.get('requires_host') and not version_matches(description['host_version'].removeprefix('v'),manifest['requires_host']):
                raise ValueError('Host version does not satisfy requires_host')
            missing=[name+' ('+constraint+')' for name,constraint in manifest.get('services',{}).get('requires',{}).items()
                if not any(version_matches(version,constraint) for version in description['provider_versions'].get(name,{}).values())]
            if missing:raise ValueError('Required providers unavailable: '+', '.join(missing))
            print('Host '+description['host_version']+'; dependencies and resources available.')
        else:
            manifest=json.loads((args.directory/'plugin.json').read_text(encoding='utf-8'))
            validate_manifest(manifest)
            if args.output and args.language=='all':
                raise ValueError('--output requires --language python or typescript')
            generators={'python':('services_generated.py',plugin_python),'typescript':('services.d.ts',plugin_typescript)}
            for language in generators if args.language=='all' else (args.language,):
                filename,generate=generators[language]
                path=args.output or args.directory/filename
                path.write_text(generate(manifest),encoding='utf-8')
    except (ValueError, OSError, SyntaxError, ServiceError, RuntimeError) as error: parser.exit(1,str(error)+'\n')
    print('Plugin '+args.command+' passed: '+str(args.directory))


if __name__=='__main__': main()
