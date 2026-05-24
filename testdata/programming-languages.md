# Programming Languages

A broad overview of three popular programming languages and their ecosystems.

## Python

Python is a high-level, interpreted language known for its readability and versatility.

### Type System

Python uses dynamic typing with optional type hints introduced in PEP 484. The `mypy` tool provides static type checking. Python's type system supports generics, unions, and structural subtyping through protocols.

### Package Management

Modern Python projects use `pyproject.toml` for metadata and build configuration. Tools like `uv`, `pip`, and `poetry` handle dependency resolution. Virtual environments isolate project dependencies.

### Concurrency

Python offers several concurrency models: `asyncio` for cooperative multitasking, `threading` for preemptive multitasking, and `multiprocessing` for true parallelism. The GIL limits CPU-bound thread performance.

## Rust

Rust is a systems programming language focused on safety, speed, and concurrency.

### Ownership Model

Rust's ownership system ensures memory safety without a garbage collector. Every value has exactly one owner at a time. References can be shared or mutable, but never both simultaneously.

### Cargo

Cargo is Rust's build system and package manager. The `Cargo.toml` file declares dependencies and metadata. Cargo handles compilation, testing, documentation generation, and publishing crates to crates.io.

### Error Handling

Rust uses `Result<T, E>` and `Option<T>` for explicit error handling. The `?` operator propagates errors upward. Custom error types can be defined with the `thiserror` or `anyhow` crates.

## Go

Go is a statically typed, compiled language designed for simplicity and efficient concurrency.

### Goroutines

Goroutines are lightweight threads managed by the Go runtime. They use growable segmented stacks, allowing hundreds of thousands of concurrent goroutines. The `go` keyword spawns a new goroutine.

### Channels

Channels provide typed communication between goroutines. Unbuffered channels synchronize senders and receivers. Buffered channels decouple them. The `select` statement multiplexes channel operations.

### Interfaces

Go interfaces are satisfied implicitly — no explicit implementation declaration is needed. This enables retroactive interface satisfaction and encourages small, focused interfaces.
