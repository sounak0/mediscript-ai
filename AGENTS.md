# MediScribe AI — Development Guidelines

## 1. Project Objective

Build a functional AI-powered teleconsultation prototype
that transcribes doctor-patient conversations and automatically
drafts structured clinical documentation for doctor approval.

Prioritize simplicity, correctness, maintainability,
performance and working functionality.

## 2. Engineering Principles

- Follow SOLID principles pragmatically.
- Follow DRY, KISS and YAGNI.
- Maintain high cohesion and low coupling.
- Follow separation of concerns.
- Prefer composition over inheritance.
- Use meaningful names and explicit dependencies.
- Prefer simple, readable and maintainable solutions.
- Avoid premature optimization and overengineering.

## 3. Code Generation Rules

- Inspect existing code before implementing changes.
- Implement only the requested functionality.
- Reuse existing components, functions and services.
- Do not generate unnecessary files or boilerplate.
- Do not create unused functions, classes or dependencies.
- Avoid unnecessary abstractions and design patterns.
- Do not create interfaces for every class.
- Do not implement speculative future requirements.
- Avoid duplicate logic and redundant API calls.
- Remove obsolete code introduced by current changes.
- Do not rewrite working code without justification.
- Avoid excessive comments and documentation.

## 4. Architecture

- Use a modular monolith with a transcription worker.
- Keep API routes thin and business logic in services.
- Separate database access from business logic.
- Keep external AI providers interchangeable.
- Use dependency injection where beneficial.
- Keep frontend UI, state and API communication separate.
- Avoid unnecessary microservices and additional infrastructure.

## 5. Coding Standards

- Follow Python PEP 8 and use type annotations.
- Use strict TypeScript and functional React components.
- Keep functions focused on a single responsibility.
- Use Pydantic for backend data validation.
- Handle errors explicitly and consistently.
- Use environment variables for configuration.
- Never hardcode credentials or secrets.
- Use existing project conventions consistently.

## 6. Performance

- Avoid unnecessary database queries and N+1 queries.
- Avoid blocking operations inside asynchronous endpoints.
- Load expensive AI models once per worker.
- Avoid repeated LLM calls for unchanged inputs.
- Minimize unnecessary LLM token consumption.
- Prevent unnecessary frontend re-renders.
- Clean up WebSockets, media tracks and audio buffers.
- Optimize based on measured bottlenecks.

## 7. AI and Healthcare Rules

- Use synthetic patient data only.
- Obtain consent before transcription.
- Never invent clinical information.
- Never independently generate diagnoses or prescriptions.
- Validate all LLM outputs against structured schemas.
- Preserve supporting transcript evidence.
- Never overwrite doctor-edited fields.
- Require explicit doctor approval.
- Never log sensitive clinical information.
- Keep manual documentation functional during AI failures.

## 8. Development Workflow

Before implementing:
- Read AGENTS.md and relevant existing code.
- Identify the simplest maintainable solution.

After implementing:
- Review changes for unnecessary code and duplication.
- Run relevant tests, linting and build checks.
- Fix errors introduced by the changes.
- Update relevant documentation and progress tracking.
- Summarize changes, test results and remaining limitations.

## 9. Guiding Principle

Write the minimum amount of clean, reliable and maintainable
code necessary to satisfy the current requirements.

Every new file, dependency, abstraction and class must have
a clear and immediate purpose.
