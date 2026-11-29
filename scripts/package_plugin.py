"""Create an installable ZIP containing a plugin folder (no executable build)."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from renpylens_sdk.developer import package_plugin as package

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('source');parser.add_argument('output');args=parser.parse_args()
    package(args.source,args.output)
