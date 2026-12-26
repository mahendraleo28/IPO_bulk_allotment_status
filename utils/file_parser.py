import pandas as pd
from typing import List
import os

class FileParsingError(Exception):
    """Custom exception for errors during file parsing."""
    pass

def parse_pan_list(file_path: str) -> List[str]:
    """
    Parses a CSV or Excel file to extract a list of PAN cards.

    Assumes the PAN cards are contained in a column named 'PAN' (case-insensitive).
    Trims whitespace and converts all PAN values to uppercase.

    Args:
        file_path (str): The path to the uploaded file.

    Returns:
        List[str]: A list of unique, standardized PAN strings.

    Raises:
        FileParsingError: If the file format is unsupported, missing the 'PAN' column,
                           or if there is an error reading the file.
    """
    if not os.path.exists(file_path):
        raise FileParsingError(f"File not found: {file_path}")

    file_extension = os.path.splitext(file_path)[1].lower()

    try:
        if file_extension == '.csv':
            df = pd.read_csv(file_path)
        elif file_extension in ['.xls', '.xlsx']:
            df = pd.read_excel(file_path)
        else:
            raise FileParsingError(f"Unsupported file format: {file_extension}")

        # Normalize column names to find 'PAN' case-insensitively
        df.columns = [col.strip().upper() for col in df.columns]

        if 'PAN' not in df.columns:
            raise FileParsingError("Missing required column: 'PAN'")

        # Drop rows where PAN is null
        pan_series = df['PAN'].dropna()

        # Clean string values, force to upper case
        cleaned_pans = pan_series.astype(str).str.strip().str.upper()

        # Remove empty strings if any generated
        non_empty_pans = cleaned_pans[cleaned_pans != '']

        # Return unique list
        return non_empty_pans.unique().tolist()

    except Exception as e:
        if isinstance(e, FileParsingError):
            raise
        raise FileParsingError(f"Error parsing file: {str(e)}") from e

if __name__ == "__main__":
    # Example usage for testing purposes
    # Create sample files for immediate testing demonstration
    try:
        sample_csv = "sample_pans.csv"
        df_csv = pd.DataFrame({'PAN': ['ABCDE1234F', '  bcdef5678g  ', 'ABCDE1234F', '', None, 'xyzph9876z']})
        df_csv.to_csv(sample_csv, index=False)
        print(f"Created {sample_csv}")

        parsed_pans = parse_pan_list(sample_csv)
        print(f"Parsed {len(parsed_pans)} unique PANs from CSV: {parsed_pans}")

        os.remove(sample_csv)
        print(f"Cleaned up {sample_csv}")

    except Exception as err:
        print(f"Error during testing: {err}")