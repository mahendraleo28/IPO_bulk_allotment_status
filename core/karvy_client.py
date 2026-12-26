import requests
from typing import Dict
from core.registrar_client import BaseRegistrarClient, AllotmentStatus, RegistrarClientError

class KarvyClient(BaseRegistrarClient):
    """Client to interact with Karvy registrar to fetch IPO status."""

    def __init__(self):
        self._root_url = "https://karisma.karvy.com/karvy/data.aspx"
        self._session = requests.Session()
        self._user_agent = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

    def get_headers(self) -> Dict[str, str]:
        """Provides standard headers for the request."""
        return {
            "User-Agent": self._user_agent,
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        }

    def fetch_allotment_status(self, client_id: str, pan: str) -> AllotmentStatus:
        """
        Scrapes allotment status from Karvy for a given PAN and IPO client ID.
        """
        # Karvy typically uses form data with specific action parameters
        payload = {
            "confid": str(client_id),
            "pan": str(pan),
            "action": "check_status"
        }

        try:
            response = self._session.post(
                self._root_url,
                data=payload,
                headers=self.get_headers(),
                timeout=15
            )
            response.raise_for_status()
            data = response.json()

            # Data parsing logic based on emulated Karvy structure
            if not data or str(data.get("status_code")) != "200":
                return AllotmentStatus(pan=pan, is_allotted=False, units_allotted=0, message=str(data.get("message", "No record found.")))
            
            # Assumed data structure: {"allotted": "15", "pan": "...", ...}
            allotted_str = str(data.get('allotted', '0'))
            allotted = int(allotted_str)
            
            return AllotmentStatus(
                pan=pan,
                is_allotted=allotted > 0,
                units_allotted=allotted,
                message="Status successfully fetched."
            )

        except requests.RequestException as e:
            # Safely handle exception argument to avoid potential list concatenation issue
            error_message = str(e)
            if isinstance(e.args, (list, tuple)):
                error_message = "".join(map(str, e.args))
            raise RegistrarClientError(f"Network error while fetching for PAN {pan}: {error_message}")
        except (ValueError, KeyError, IndexError) as e:
            error_message = str(e)
            if isinstance(e.args, (list, tuple)):
                error_message = "".join(map(str, e.args))
            raise RegistrarClientError(f"Parsing error for PAN {pan}: {error_message}")
