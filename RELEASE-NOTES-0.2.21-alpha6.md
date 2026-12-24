# 0.2.21-alpha6

Fixes NetworkManager profile creation on overlay-enabled Raspberry Pis. Existing installations migrate profiles during the software update. Profiles are restored from the boot partition before NetworkManager starts. The agent retries missing centrally managed profiles.
