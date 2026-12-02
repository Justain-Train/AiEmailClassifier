"""HTML → plain text. The original HTML is never stored (API.md §3)."""

from bs4 import BeautifulSoup


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    # Keep link targets visible as text so URL features and evidence still work.
    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if href and href not in a.get_text():
            a.append(f" ({href})")
    text = soup.get_text("\n")
    lines = (line.strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)
