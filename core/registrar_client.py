import requests
from typing import Dict
from dataclasses import dataclass
from abc import ABC, abstractmethod
import base64
import json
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
