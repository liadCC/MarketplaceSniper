"""Ports (interfaces) for the volatile, swappable parts of the system.

Hexagonal/ports-and-adapters: business logic depends on these abstractions, never on
concrete vendors. Each has one or more adapters under the matching implementation
package (scrapers/, notifications/, ai/, etc.).
"""
