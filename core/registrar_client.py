import requests
from typing import Dict
from dataclasses import dataclass
from abc import ABC, abstractmethod
import base64
import json
import re
import xml.etree.ElementTree as ElementTree

@dataclass
class AllotmentStatus:
    """Represents the allotment status for a single PAN."""
    pan: str
    is_allotted: bool
    units_allotted: int
    message: str
    applicant_name: str = ""

class RegistrarClientError(Exception):
    """Base exception for RegistrarClient errors."""
    pass

class BaseRegistrarClient(ABC):
    """Abstract base class for registrar clients."""

    @abstractmethod
    def fetch_allotment_status(self, client_id: str, pan: str) -> AllotmentStatus:
        """
        Fetches allotment status for a given PAN and IPO client ID.

        Args:
            client_id: The ID of the IPO from the registrar.
            pan: The PAN card number.

        Returns:
            AllotmentStatus object with results.

        Raises:
            RegistrarClientError: If network request fails or parsing fails.
        """
        pass


class KFintechClient(BaseRegistrarClient):
    """Client to discover and query IPO allotments from KFintech."""

    def __init__(self):
        self._root_url = "https://ipostatus.kfintech.com"
        self._api_url = "https://0uz601ms56.execute-api.ap-south-1.amazonaws.com/prod/api/query"
        self._session = requests.Session()
        self._user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

    def get_headers(self) -> Dict[str, str]:
        return {
            "User-Agent": self._user_agent,
            "Accept": "application/json,text/plain,*/*",
            "Referer": f"{self._root_url}/",
        }

    def fetch_ipo_list(self) -> list:
        page = self._session.get(self._root_url + "/", headers=self.get_headers(), timeout=15)
        page.raise_for_status()

        bundle_match = re.search(r'<script[^>]+src="([^"]*?/static/js/main\.[^"]+\.js)"', page.text)
        if not bundle_match:
            return []

        bundle_path = bundle_match.group(1)
        bundle_url = bundle_path if bundle_path.startswith("http") else self._root_url + bundle_path
        bundle = self._session.get(bundle_url, headers=self.get_headers(), timeout=15)
        bundle.raise_for_status()

        array_match = re.search(r"JSON\.parse\('(\[\{.*?\}\])'\)", bundle.text)
        if not array_match:
            return []

        try:
            ipo_array = json.loads(array_match.group(1))
        except (json.JSONDecodeError, IndexError):
            return []

        ipos = []
        for ipo in ipo_array:
            client_id = str(ipo.get("clientId", "")).strip()
            name = str(ipo.get("name", "")).strip()
            if client_id and name:
                ipos.append({"id": client_id, "name": name, "source": "kfintech", "value": f"kfintech:{client_id}"})
        return ipos

    def fetch_allotment_status(self, client_id: str, pan: str) -> AllotmentStatus:
        try:
            response = self._session.get(
                self._api_url,
                params={"type": "pan"},
                headers={**self.get_headers(), "reqparam": pan, "client_id": str(client_id)},
                timeout=15,
            )
            if response.status_code == 404:
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="No allotment record found.")
            response.raise_for_status()

            payload = response.json()
            if isinstance(payload, list):
                records = payload
            elif isinstance(payload, dict):
                records = payload.get("data") or payload.get("records") or payload.get("result") or payload.get("Results")
                if records is None:
                    records = [payload]
                elif not isinstance(records, list):
                    records = [records]
            else:
                records = []

            if not records:
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="No allotment record found.")

            record = records[0]
            if not isinstance(record, dict):
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="No allotment record found.")

            allotted_text = str(record.get("All_Shares", record.get("allShares", record.get("Allotted_Shares", "0")))).replace(",", "").strip()
            try:
                allotted = int(float(allotted_text or "0"))
            except ValueError:
                allotted = 0

            name = str(record.get("Name", record.get("name", ""))).strip()
            return AllotmentStatus(
                pan=pan,
                is_allotted=allotted > 0,
                units_allotted=allotted,
                message="Status successfully fetched.",
                applicant_name=name,
            )
        except requests.RequestException as error:
            raise RegistrarClientError(f"Network error while fetching for PAN {pan}: {error}")


class LinkIntimeClient(BaseRegistrarClient):
    """Client to interact with Link Intime registrar to fetch IPO status."""

    def __init__(self):
        self._root_url = "https://in.mpms.mufg.com/Initial_Offer/IPO.aspx"
        self._session = requests.Session()
        self._user_agent = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

    def fetch_ipo_list(self) -> list:
        """Fetches the available IPO names and client IDs from the registrar."""
        response = self._session.post(
            f"{self._root_url}/GetDetails",
            data="{}",
            headers=self.get_headers(),
            timeout=15,
        )
        response.raise_for_status()
        response_data = response.json()
        xml_text = response_data.get("d")
        if not isinstance(xml_text, str) or not xml_text:
            return []

        root = ElementTree.fromstring(xml_text)
        ipos = []
        for table in root.findall("Table"):
            company_id = table.findtext("company_id", "").strip()
            company_name = table.findtext("companyname", "").strip()
            if company_id and company_name:
                ipos.append({"id": company_id, "name": company_name})
        return ipos

    def get_headers(self) -> Dict[str, str]:
        """Provides headers for the registrar's ASP.NET JSON endpoints."""
        return {
            "User-Agent": self._user_agent,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/json; charset=utf-8",
            "Referer": "https://in.mpms.mufg.com/Initial_Offer/public-issues.html",
            "X-Requested-With": "XMLHttpRequest",
        }

    @staticmethod
    def _encrypt_token(token: str) -> str:
        """Reproduces the CryptoJS AES-CBC token encoding used by the browser."""
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        key = b"8080808080808080"
        padder = padding.PKCS7(128).padder()
        padded = padder.update(token.encode("utf-8")) + padder.finalize()
        encryptor = Cipher(algorithms.AES(key), modes.CBC(key)).encryptor()
        return base64.b64encode(encryptor.update(padded) + encryptor.finalize()).decode("ascii")

    def fetch_allotment_status(self, client_id: str, pan: str) -> AllotmentStatus:
        """
        Scrapes allotment status from Link Intime for a given PAN and IPO client ID.
        """
        payload = {"clientid": str(client_id), "PAN": str(pan), "IFSC": "", "CHKVAL": "1", "token": ""}

        try:
            headers = self.get_headers()

            details = self._session.post(
                f"{self._root_url}/GetDetails_CLT",
                data=json.dumps({"CLIENTID": str(client_id)}),
                headers=headers,
                timeout=15
            )
            details.raise_for_status()

            token_response = self._session.post(
                f"{self._root_url}/generateToken",
                data="{}",
                headers=headers,
                timeout=15
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            raw_token = token_data.get("d")
            if not raw_token:
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="Status not available: registrar did not return a lookup token.")

            payload["token"] = self._encrypt_token(str(raw_token))
            response = self._session.post(
                f"{self._root_url}/SearchOnPan",
                data=json.dumps(payload),
                headers=headers,
                timeout=15
            )
            response.raise_for_status()

            response_data = response.json()
            xml_text = response_data.get("d")
            if not isinstance(xml_text, str) or not xml_text:
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="No allotment record found.")

            root = ElementTree.fromstring(xml_text)
            table = root.find("Table")
            if table is None:
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message="No allotment record found.")

            allot_element = table.find("ALLOT")
            allotted_str = allot_element.text.strip() if allot_element is not None and allot_element.text else "0"
            allotted = int(allotted_str.replace(",", ""))

            name_element = table.find("NAME1")
            applicant_name = name_element.text.strip() if name_element is not None and name_element.text else ""

            return AllotmentStatus(
                pan=pan,
                is_allotted=allotted > 0,
                units_allotted=allotted,
                message="Status successfully fetched.",
                applicant_name=applicant_name,
            )

        except requests.RequestException as e:
            # Safely handle exception argument to avoid potential list concatenation issue
            error_message = str(e)
            if isinstance(e.args, (list, tuple)):
                error_message = "".join(map(str, e.args))
            raise RegistrarClientError(f"Network error while fetching for PAN {pan}: {error_message}")
        except (ValueError, KeyError, IndexError, AttributeError) as e:
            error_message = str(e)
            if isinstance(e.args, (list, tuple)):
                error_message = "".join(map(str, e.args))
            raise RegistrarClientError(f"Parsing error for PAN {pan}: {error_message}")

if __name__ == "__main__":
    # Test block to demonstrate usage
    client = LinkIntimeClient()
    try:
        # Example data, would fail with actual endpoint without valid parameters
        status = client.fetch_allotment_status("123", "ABCDE1234F")
        print(f"Status: {status}")
    except RegistrarClientError as err:
        print(f"Error: {err}")
