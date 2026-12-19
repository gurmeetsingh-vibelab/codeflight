"""Multi-language evaluation registry for CodeFlight workspaces and verification suites."""

from __future__ import annotations

import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    """Declarative specification for a supported programming/engineering language."""

    id: str
    name: str
    category: str
    extensions: tuple[str, ...]
    monaco_language: str
    runtime_binaries: tuple[str, ...]
    test_runners: tuple[str, ...]
    default_test_command: str
    notes: str


SUPPORTED_LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        id="python",
        name="Python",
        category="Backend & Data",
        extensions=(".py", ".pyi"),
        monaco_language="python",
        runtime_binaries=("python", "python3"),
        test_runners=("pytest", "python -m unittest"),
        default_test_command="pytest -q",
        notes="Full AST syntax guard, pytest/unittest execution, FastAPI/Django/ML/async support.",
    ),
    LanguageSpec(
        id="typescript",
        name="TypeScript",
        category="Full-Stack & Backend",
        extensions=(".ts", ".tsx", ".mts", ".cts"),
        monaco_language="typescript",
        runtime_binaries=("node", "npm", "npx"),
        test_runners=("npm test", "npx vitest run", "npx jest", "npx tsx --test"),
        default_test_command="npm test",
        notes="Node.js / Express / NestJS / React / Vitest / Jest evaluation support.",
    ),
    LanguageSpec(
        id="javascript",
        name="JavaScript (Node.js)",
        category="Full-Stack & Backend",
        extensions=(".js", ".jsx", ".mjs", ".cjs"),
        monaco_language="javascript",
        runtime_binaries=("node", "npm"),
        test_runners=("node --test", "npm test", "npx jest"),
        default_test_command="node --test",
        notes="Built-in node --check syntax guard and native node --test / Jest runner.",
    ),
    LanguageSpec(
        id="java",
        name="Java",
        category="Enterprise & Systems",
        extensions=(".java",),
        monaco_language="java",
        runtime_binaries=("javac", "java", "mvn", "gradle"),
        test_runners=("mvn test", "gradle test", "javac & java"),
        default_test_command="mvn -q test",
        notes="Supports JUnit, Maven, Gradle, and standalone javac/java verification harnesses.",
    ),
    LanguageSpec(
        id="cpp",
        name="C++",
        category="Systems & Performance",
        extensions=(".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"),
        monaco_language="cpp",
        runtime_binaries=("g++", "clang++", "cmake", "ctest"),
        test_runners=("g++ -std=c++20", "ctest --output-on-failure", "make test"),
        default_test_command="ctest --output-on-failure",
        notes="Supports C++17/C++20 concurrency, STL, GoogleTest/Catch2, and CMake/Make builds.",
    ),
    LanguageSpec(
        id="c",
        name="C",
        category="Systems & Embedded",
        extensions=(".c", ".h"),
        monaco_language="c",
        runtime_binaries=("gcc", "clang", "make"),
        test_runners=("gcc", "make test"),
        default_test_command="make test",
        notes="Low-level memory safety, POSIX systems, networking, and Makefile projects.",
    ),
    LanguageSpec(
        id="csharp",
        name="C# / .NET",
        category="Enterprise & Backend",
        extensions=(".cs", ".csproj", ".sln"),
        monaco_language="csharp",
        runtime_binaries=("dotnet",),
        test_runners=("dotnet test", "dotnet build"),
        default_test_command="dotnet test",
        notes="xUnit/NUnit/MSTest suites and ASP.NET Core / concurrency assessments.",
    ),
    LanguageSpec(
        id="go",
        name="Go",
        category="Cloud & Distributed Systems",
        extensions=(".go",),
        monaco_language="go",
        runtime_binaries=("go",),
        test_runners=("go test ./...", "go test -race ./..."),
        default_test_command="go test ./...",
        notes="Native race detector (-race), goroutine/channel concurrency, and microservices.",
    ),
    LanguageSpec(
        id="rust",
        name="Rust",
        category="Systems & Performance",
        extensions=(".rs",),
        monaco_language="rust",
        runtime_binaries=("cargo", "rustc"),
        test_runners=("cargo test", "cargo check"),
        default_test_command="cargo test",
        notes="Ownership, async Tokio, and safe concurrency assessments via Cargo.",
    ),
    LanguageSpec(
        id="sql",
        name="SQL / Data Engineering",
        category="Data & Analytics",
        extensions=(".sql",),
        monaco_language="sql",
        runtime_binaries=("python", "sqlite3"),
        test_runners=("pytest -q", "sqlite3"),
        default_test_command="pytest -q",
        notes="Query optimization, schema migrations, window functions, and transactional integrity.",
    ),
    LanguageSpec(
        id="ruby",
        name="Ruby",
        category="Web & Scripting",
        extensions=(".rb",),
        monaco_language="ruby",
        runtime_binaries=("ruby", "bundle"),
        test_runners=("rspec", "bundle exec rspec", "ruby"),
        default_test_command="bundle exec rspec",
        notes="Rails/Sinatra backend debugging and RSpec behavioral testing.",
    ),
    LanguageSpec(
        id="php",
        name="PHP",
        category="Web & Backend",
        extensions=(".php",),
        monaco_language="php",
        runtime_binaries=("php", "composer"),
        test_runners=("phpunit", "vendor/bin/phpunit", "php -l"),
        default_test_command="vendor/bin/phpunit",
        notes="PHPUnit backend APIs, auth flows, and Laravel/Symfony services.",
    ),
    LanguageSpec(
        id="kotlin",
        name="Kotlin",
        category="Backend & Mobile",
        extensions=(".kt", ".kts"),
        monaco_language="kotlin",
        runtime_binaries=("kotlinc", "gradle", "java"),
        test_runners=("gradle test",),
        default_test_command="gradle test",
        notes="JVM backend services, coroutines, and Gradle test suites.",
    ),
    LanguageSpec(
        id="devops_iac",
        name="DevOps / IaC (Docker, K8s, Shell, Terraform)",
        category="Infrastructure & SRE",
        extensions=(".yaml", ".yml", ".tf", ".hcl", ".sh", ".conf", "Dockerfile"),
        monaco_language="yaml",
        runtime_binaries=("bash", "sh", "python"),
        test_runners=("pytest -q", "bash -n"),
        default_test_command="pytest -q",
        notes="Dockerfile multi-stage builds, Kubernetes manifests, Nginx configs, CI/CD, and shell scripts.",
    ),
)

ALLOWED_SAFE_TEST_EXECUTABLES: frozenset[str] = frozenset(
    {
        "pytest",
        "python",
        "python3",
        "node",
        "npm",
        "npx",
        "go",
        "cargo",
        "rustc",
        "javac",
        "java",
        "mvn",
        "gradle",
        "g++",
        "gcc",
        "clang++",
        "clang",
        "cmake",
        "ctest",
        "make",
        "dotnet",
        "ruby",
        "rspec",
        "bundle",
        "php",
        "phpunit",
        "bash",
        "sh",
    }
)


def is_runtime_available(binaries: tuple[str, ...]) -> bool:
    """Return True if at least one runtime/compiler binary is available on PATH."""
    return any(shutil.which(binary) is not None for binary in binaries)


def list_supported_languages_with_status() -> list[dict[str, object]]:
    """Return all supported languages along with live runtime availability on this host."""
    items: list[dict[str, object]] = []
    for spec in SUPPORTED_LANGUAGES:
        available = is_runtime_available(spec.runtime_binaries)
        detected = [b for b in spec.runtime_binaries if shutil.which(b) is not None]
        items.append(
            {
                "id": spec.id,
                "name": spec.name,
                "category": spec.category,
                "extensions": list(spec.extensions),
                "monaco_language": spec.monaco_language,
                "test_runners": list(spec.test_runners),
                "default_test_command": spec.default_test_command,
                "runtime_available": available,
                "detected_binaries": detected,
                "notes": spec.notes,
            }
        )
    return items
