"""Tech vocabulary used to find skills in job text and to fact-check generated text."""
from __future__ import annotations
import re

CANONICAL = [
    # languages
    "python", "java", "javascript", "typescript", "sql", "c++", "c#", "golang", "rust",
    "kotlin", "swift", "php", "ruby", "scala", "bash",
    # frontend
    "react", "next.js", "vite", "redux", "tailwind css", "bootstrap", "framer motion",
    "vue", "angular", "html", "css",
    # backend
    "node.js", "express.js", "fastapi", "flask", "django", "spring boot", "websockets",
    "jwt", "graphql", "rest api", "grpc",
    # data
    "mongodb", "postgresql", "mysql", "redis", "supabase", "qdrant", "pinecone", "chroma",
    "sqlite", "firebase", "elasticsearch", "kafka",
    # ai
    "rag", "langchain", "langgraph", "llm", "openai", "groq", "gemini", "llama 3", "mcp",
    "pytorch", "tensorflow", "scikit-learn", "yolov8", "opencv", "hugging face",
    "transformers", "nlp", "computer vision", "machine learning", "deep learning",
    "pandas", "numpy",
    # devops
    "docker", "kubernetes", "github actions", "ci/cd", "aws", "gcp", "azure", "terraform",
    "linux", "git", "vercel", "render", "nginx",
    # misc tools
    "maplibre", "turf.js", "ndvi", "stripe", "cloudinary", "passport.js", "joi", "jest", "pytest",
]

ALIASES = {
    "google gemini": "gemini", "postgres": "postgresql", "nodejs": "node.js", "node": "node.js",
    "expressjs": "express.js", "express": "express.js", "reactjs": "react", "react.js": "react",
    "nextjs": "next.js", "k8s": "kubernetes", "js": "javascript", "ts": "typescript",
    "tailwind": "tailwind css", "tailwindcss": "tailwind css", "github action": "github actions",
    "cicd": "ci/cd", "ci cd": "ci/cd", "go": "golang", "scikit learn": "scikit-learn",
    "sklearn": "scikit-learn", "llama3": "llama 3", "llama-3": "llama 3",
    "huggingface": "hugging face", "mongo": "mongodb", "amazon web services": "aws",
    "google cloud": "gcp", "restful": "rest api", "rest apis": "rest api",
    "large language model": "llm", "large language models": "llm",
    "retrieval augmented generation": "rag", "retrieval-augmented generation": "rag",
    "model context protocol": "mcp",
}

# Too ambiguous to detect in free text (still normalised when they are skill names).
_AMBIGUOUS_IN_TEXT = {"node", "express", "go", "js", "ts"}


def norm(term: str) -> str:
    t = re.sub(r"\s+", " ", term.strip().lower())
    return ALIASES.get(t, t)


def _build_patterns():
    forms: dict[str, str] = {c: c for c in CANONICAL}
    for alias, canon in ALIASES.items():
        if alias not in _AMBIGUOUS_IN_TEXT:
            forms[alias] = canon
    return [
        (re.compile(r"(?<![\w+#./-])" + re.escape(form) + r"(?![\w+#-])", re.I), canon)
        for form, canon in forms.items()
    ]


_PATTERNS = _build_patterns()


def find_terms(text: str) -> set[str]:
    """Canonical tech terms mentioned in text."""
    return {canon for pat, canon in _PATTERNS if pat.search(text)}
