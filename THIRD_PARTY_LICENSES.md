# Third-Party Licenses & Software Inventory

**MCP for Zelio** is an independent open-source project. Original code in this repository is licensed under the **MIT License** ([LICENSE](LICENSE)).

This file documents the third-party open-source dependencies declared in [pyproject.toml](pyproject.toml) (versions and license metadata verified from the installed environment) as well as the boundary with external proprietary software.

---

## 1. Direct Runtime Dependencies

| Package | Verified Version | License | Upstream / Source |
| :--- | :--- | :--- | :--- |
| `mcp` | `2.3.0` | MIT | https://github.com/modelcontextprotocol/python-sdk |
| `pydantic` | `2.14.4` | MIT | https://github.com/pydantic/pydantic |
| `pydantic-settings` | `2.16.4` | MIT | https://github.com/pydantic/pydantic-settings |
| `psutil` | `7.2.2` | BSD-3-Clause | https://github.com/giampaolo/psutil |
| `pywinauto` | `0.6.9` | BSD-3-Clause | https://github.com/pywinauto/pywinauto |
| `pywin32` *(installed with Windows automation)* | `312` | PSF | https://github.com/mhammond/pywin32 |
| `pillow` | `13.0.0` | MIT-CMU | https://github.com/python-pillow/Pillow |
| `pyautogui` | `0.9.54` | BSD | https://github.com/asweigart/pyautogui |

---

## 2. Development & Verification Dependencies (`[project.optional-dependencies].dev`)

| Package | Verified Version | License | Upstream / Source |
| :--- | :--- | :--- | :--- |
| `pytest` | `9.2.0` | MIT | https://github.com/pytest-dev/pytest |
| `pytest-asyncio` | `1.5.0` | Apache-2.0 | https://github.com/pytest-dev/pytest-asyncio |
| `ruff` | `0.17.7` | MIT | https://docs.astral.sh/ruff |

---

## 3. Proprietary External Software Notice

- **Schneider Electric** and **Zelio Soft 2** are proprietary trademarks/products of their respective owners.
- **MCP for Zelio** does **not** include, bundle, mirror, or redistribute any Zelio Soft 2 binaries, installers, DLLs, icons, or proprietary source code.
- Live Windows UI features require users to install and license Zelio Soft 2 independently in accordance with vendor license terms.
- See [docs/legal-disclaimer.md](docs/legal-disclaimer.md) for the full project disclaimer.
