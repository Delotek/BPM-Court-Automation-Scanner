"""Auto-Process (Include/Exclude) Step 1: Lexis Advance browser connection.

All Lexis/CDP logic for the Auto-Process tab lives exclusively in this package
per the strict folder boundary. The GUI layer stays thin and only calls into
these modules from a worker thread.

Submodules:
    lexis_status   -- pure state enum + URL/DOM classification
    lexis_profile  -- isolated profile dir + fixed port 9222 resolution
    lexis_browser  -- launch/attach via CDPBrowserSession; page snapshot gathering
"""

from __future__ import annotations