"""Capture actual validation process output. Use --saved-evaluation to avoid new API calls."""
import argparse
import subprocess
import sys
from datetime import datetime, timezone
from titancloud.config import ROOT, ARTIFACTS


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saved-evaluation',action='store_true')
    args=parser.parse_args()
    commands=[['ingest.py'],['-m','unittest','discover','-s','tests','-v'],['evaluate.py']+(['--show-saved'] if args.saved_evaluation else []),['prepare_submission.py']]
    ARTIFACTS.mkdir(exist_ok=True)
    with (ARTIFACTS/'terminal_execution.log').open('w') as log:
        def emit(s):
            print(s,end='',flush=True);log.write(s);log.flush()
        emit(f'Validation execution UTC: {datetime.now(timezone.utc).isoformat()}\n')
        emit('Saved-evaluation mode: '+str(args.saved_evaluation)+' (saved results came from the live Gemini API run recorded in evaluation_results.json)\n')
        for command in commands:
            emit('\n$ python '+' '.join(command)+'\n')
            process=subprocess.Popen([sys.executable,*command],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            for line in process.stdout:emit(line)
            status=process.wait()
            emit(f'Exit status: {status}\n')
            if status:raise SystemExit(status)
        emit('\nValidation completed successfully.\n')

if __name__=='__main__':main()
