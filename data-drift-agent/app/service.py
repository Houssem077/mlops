import hashlib
import re

# ----------------------------------------------------------------
# Extraction des champs utiles depuis un log Filebeat
# ----------------------------------------------------------------
def extract_from_filebeat_log(log: dict) -> dict:
    """
    Extrait uniquement les champs pertinents d'un log Filebeat/Docker.
    Ignore tout le bruit (labels Traefik, metadata, IDs Docker...).
    """
    raw_message = log.get("message", "")
    
    # Contexte utile
    container = log.get("container", {})
    service   = container.get("name", log.get("source", "unknown"))
    image     = container.get("image", {}).get("name", "unknown")
    host      = log.get("host", {}).get("name", "unknown")
    timestamp = log.get("@timestamp", "")
    stream    = log.get("stream", "")

    return {
        "raw_message": raw_message,
        "service":     service,
        "image":       image,
        "host":        host,
        "timestamp":   timestamp,
        "stream":      stream,
    }


# ----------------------------------------------------------------
# Extraction du type et message d'erreur depuis le champ message
# ----------------------------------------------------------------
def extract_error_info(raw_message: str) -> tuple[str, str]:
    """
    Exemples de formats supportés :
      "ERROR:backend:ERROR: HTTP 403 - GET /api/v1/users/me"
      "ERROR KeyError: 'user_id' not found at line 42"
      "Exception: connection refused"
    """
    # Format Filebeat : "LEVEL:logger:MESSAGE"
    filebeat_pattern = re.match(
        r'^(ERROR|WARNING|CRITICAL|INFO):[\w.]+:(.+)$',
        raw_message.strip()
    )
    if filebeat_pattern:
        raw_message = filebeat_pattern.group(2).strip()

    # HTTP error : "ERROR: HTTP 403 - GET /api/v1/users/me"
    http_match = re.search(
        r'HTTP\s+(\d{3})\s*-\s*(GET|POST|PUT|DELETE|PATCH)\s+(\S+)',
        raw_message
    )
    if http_match:
        status_code = http_match.group(1)
        method      = http_match.group(2)
        # Normalise le path : retire les IDs numériques
        path = re.sub(r'/\d+', '/<id>', http_match.group(3))
        return f"HTTP{status_code}", f"{method} {path}"

    # Format classique : "SomeError: message"
    classic_match = re.search(
        r'([A-Z][a-zA-Z]*(Error|Exception|Warning)):\s*(.+)',
        raw_message
    )
    if classic_match:
        return classic_match.group(1), classic_match.group(3).strip()

    # Fallback
    return "UnknownError", raw_message.strip()


# ----------------------------------------------------------------
# Normalisation du message
# ----------------------------------------------------------------
def normalize_message(message: str) -> str:
    """
    Rend le message stable entre occurrences :
    - remplace les IDs/nombres par <N>
    - remplace les IPs par <IP>
    - remplace les paths par <PATH>
    - remplace les tokens/UUIDs par <TOKEN>
    - lowercase
    """
    # UUIDs
    message = re.sub(
        r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
        '<UUID>', message, flags=re.IGNORECASE
    )
    # IPs
    message = re.sub(r'\b\d{1,3}(\.\d{1,3}){3}\b', '<IP>', message)
    # Paths absolus
    message = re.sub(r'(/[\w./-]+)', '<PATH>', message)
    # Nombres isolés
    message = re.sub(r'\b\d+\b', '<N>', message)

    return message.lower().strip()


# ----------------------------------------------------------------
# Génération du fingerprint
# ----------------------------------------------------------------
def compute_fingerprint(error_type: str, normalized_message: str) -> str:
    raw = f"{error_type.lower()}:{normalized_message}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]