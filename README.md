# 🛠️ autodep (Reboot)

> A modular dependency manager for any project. Currently supports Python, with architecture ready for Node.js and Rust.

## 🚀 Features
- **Smart Detection**: Automatically identifies project language (Python, Node, etc.).
- **Adapter Architecture**: Extensible design using the Adapter Pattern.
- **Dependency Scanning**: Parses source code to find imported libraries.
- **Safety First**: Respects virtual environments and ignored directories (like `node_modules`).

## 📦 Architecture
The project is split into:
1.  **Core**: Interfaces and Configuration.
2.  **Adapters**: Language-specific logic (`PythonAdapter`).
3.  **CLI**: The orchestrator that manages user interaction.

## 🛠️ Usage
```bash
# Install
make install

# Run
make run

# Run on specific path
autodep /path/to/project

### 🧪 3. Tests

**`tests/__init__.py`**
```python
# Makes 'tests' a package