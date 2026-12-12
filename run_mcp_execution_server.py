"""Private subprocess entry point; no HTTP listener or real services."""
import argparse
from tools.mcp_execution import build_server

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case_id')
    args = parser.parse_args()
    build_server(args.case_id).run(transport='stdio')
