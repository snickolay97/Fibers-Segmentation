"""Local CLI used by the annotation editor and by reproducible batch scripts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from src.default_settings import SEGMENTATION_TRAINING_DEFAULTS as DEFAULTS
from src.desktop import segmentation_runs as runs
from src.desktop.segmentation_lock import OperationLock


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest='action',required=True)
    for action in ('readiness','snapshot','start','worker','resume','status','cancel','compare','activate','rollback'):
        parser = actions.add_parser(action)
        parser.add_argument('--project',type=Path,required=True,help='Explicit existing project.json')
        if action in ('readiness','snapshot','start'):
            parser.add_argument('--seed',type=int,default=DEFAULTS['seed'])
        if action in ('readiness','snapshot'):
            parser.add_argument('--within-source-demo',action='store_true')
            parser.add_argument('--synthetic-generation', help='Include eligible train-only tiles from Generation_NNN.')
            parser.add_argument('--synthetic-percent', type=int, help='Cap synthetic train samples at 1–99 percent.')
        if action in ('worker','resume','status','cancel','compare','activate'):
            parser.add_argument('--run',required=True)
        if action=='worker':
            parser.add_argument('--resume',action='store_true')
        if action=='start':
            parser.add_argument('--snapshot',type=Path,required=True)
            parser.add_argument('--profile',choices=runs.SAM1,required=True)
            parser.add_argument('--base',type=Path)
            parser.add_argument('--parent-run')
            parser.add_argument('--epochs',type=int,default=DEFAULTS['epochs'])
            parser.add_argument('--patience',type=int,default=DEFAULTS['patience'])
            parser.add_argument('--learning-rate',type=float,default=DEFAULTS['learning_rate'])
        if action in ('start','compare'):
            parser.add_argument('--device',choices=('cuda','cpu'),default=DEFAULTS['device'])
        if action=='compare':
            parser.add_argument('--split',choices=('validation','test'),default='validation')
            baseline = parser.add_mutually_exclusive_group()
            baseline.add_argument('--reference',choices=(*runs.SAM1,'sam2.1_hiera_small'))
            baseline.add_argument('--reference-run', help='Compare with a previously trained candidate on the same frozen split.')
        if action=='activate':
            parser.add_argument('--reviewed',action='store_true')
            parser.add_argument('--experimental',action='store_true')
            parser.add_argument('--previous-settings',type=json.loads)
    args = cli.parse_args(argv)
    file = args.project.resolve(strict=True)
    if not file.is_file():
        raise ValueError('Select a project.json file.')
    root = file.parent
    if args.action in ('readiness','snapshot'):
        from src.desktop.project import Project
        from src.desktop.segmentation_snapshot import inspect_readiness, build_snapshot
        from src.desktop.storage_names import version_path
        project = Project.load(file,recover_labels=False)
        options = dict(seed=args.seed, allow_within_source_demo=args.within_source_demo,
                       synthetic_generation=args.synthetic_generation, synthetic_percent=args.synthetic_percent)
        if args.action=='readiness':
            result = inspect_readiness(project,**options)
        else:
            catalog = runs.model_root(root)/'Snapshots'
            with OperationLock(catalog/'.write.lock'):
                path = version_path(catalog,'Snapshot')
                result = build_snapshot(project,path,**options)
                result = dict(path=str(path),counts=result['counts'],split_mode=result['split_mode'])
    elif args.action=='start':
        config = {key:getattr(args,key) for key in DEFAULTS}
        path = runs.prepare_run(root,args.snapshot,args.profile,args.base,config,parent_run=args.parent_run)
        result = runs.launch(root,path.name)
    elif args.action=='worker':
        result = runs.execute(root,args.run,resume=args.resume)
    elif args.action=='resume':
        result = runs.launch(root,args.run,resume=True)
    elif args.action=='cancel':
        result = runs.cancel(root,args.run)
    elif args.action=='status':
        result = runs.status(runs.run_path(root,args.run))
    elif args.action=='activate':
        if args.previous_settings is not None and not isinstance(args.previous_settings,dict):
            raise ValueError('Previous settings must be a JSON object.')
        result = runs.activate(root,args.run,reviewed=args.reviewed,experimental=args.experimental,previous=args.previous_settings)
    elif args.action=='rollback':
        result = runs.rollback(root)
    else:
        python = runs.training_python()
        # A virtual environment can symlink to the same base Python as the caller.
        if Path(sys.executable).absolute() != python.absolute():
            for name in (args.run, args.reference_run):
                if name is not None and not runs.RUN.fullmatch(name):
                    raise ValueError('Invalid segmentation run ID.')
            # Rebuild the parsed request so changing cwd cannot select another project.
            command = [str(python), '-B', '-m', 'tools.segmentation_training', 'compare',
                       '--project', str(file), '--run', args.run, '--split', args.split,
                       '--device', args.device]
            if args.reference:
                command.extend(['--reference', args.reference])
            if args.reference_run:
                command.extend(['--reference-run', args.reference_run])
            return subprocess.run(command, cwd=runs.APP).returncode  # noqa: S603 - Fixed training environment, module and validated options. Propagate its exit code.
        from src.desktop.segmentation_compare import compare
        result = compare(root,args.run,split=args.split,reference=args.reference,reference_run=args.reference_run,device=args.device)
    print(json.dumps(result,ensure_ascii=True,allow_nan=False))
    return 0


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        print(json.dumps({'error':str(error)},ensure_ascii=True), file=sys.stderr)
        raise SystemExit(1) from None
