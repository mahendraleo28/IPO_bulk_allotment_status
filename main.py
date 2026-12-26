import argparse
import sys
from typing import List

from utils.file_parser import parse_pan_list, FileParsingError
from core.registrar_client import LinkIntimeClient, BaseRegistrarClient, AllotmentStatus, RegistrarClientError
from core.karvy_client import KarvyClient

def process_ipo_allotment(file_path: str, ipo_id: str, registrar: str) -> None:
    """
    Orchestrates parsing of PAN file and fetching allotment status.

    Args:
        file_path (str): Path to the PAN list file (CSV/Excel).
        ipo_id (str): The ID of the IPO to check.
        registrar (str): The name of the registrar to use.
    """
    try:
        print(f"Parsing file: {file_path}")
        pans = parse_pan_list(file_path)
        print(f"Found {len(pans)} unique non-empty PANs.")

        if not pans:
            print("No PANs found to process.")
            return

        client: BaseRegistrarClient
        if registrar == 'karvy':
            client = KarvyClient()
        else:
            client = LinkIntimeClient()

        results: List[AllotmentStatus] = []

        print(f"Checking status for IPO ID: {ipo_id} using {registrar}...")
        for count, pan in enumerate(pans, 1):
            try:
                # Simulation note: real data might need specific ipo_id formatting
                status = client.fetch_allotment_status(ipo_id, pan)
                results.append(status)
                print(f"[{count}/{len(pans)}] Processed PAN: {pan}")
            except RegistrarClientError as e:
                print(f"[{count}/{len(pans)}] Error checking PAN {pan}: {str(e)}")
                # Append a dummy status to represent failure for tracking
                results.append(AllotmentStatus(
                    pan=pan,
                    is_allotted=False,
                    units_allotted=0,
                    message=f"Error: {str(e)}"
                ))

        print("\n--- Allotment Report ---")
        print(f"{'PAN':<12} | {'Status':<12} | {'Units':<5} | {'Message'}")
        print("-" * 60)
        
        for res in results:
            status_str = "Allotted" if res.is_allotted else "Not Allotted"
            print(f"{res.pan:<12} | {status_str:<12} | {res.units_allotted:<5} | {res.message}")

    except FileParsingError as e:
        print(f"File Parsing Error: {str(e)}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"An unexpected error occurred: {str(e)}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IPO Allotment status checker.")
    parser.add_argument("file_path", help="Path to the file containing list of PANs (CSV/XLSX)")
    parser.add_argument("ipo_id", help="Registrar identifier for the specific IPO")
    parser.add_argument("--registrar", choices=["linkintime", "karvy"], default="linkintime", help="Registrar to check with (default: linkintime)")

    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)

    args = parser.parse_args()

    process_ipo_allotment(args.file_path, args.ipo_id, args.registrar)
