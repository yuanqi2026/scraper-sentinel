"""Compatibility metadata for editable installs on older setuptools versions."""

from setuptools import find_packages, setup

setup(
    name="scraper-sentinel",
    version="0.1.0",
    description="Detect silent scraper drift and suggest evidence-backed repairs.",
    package_dir={"": "src"},
    packages=find_packages("src"),
    python_requires=">=3.9",
    install_requires=["beautifulsoup4>=4.12", "httpx>=0.27", "PyYAML>=6.0"],
    entry_points={"console_scripts": ["sentinel=scraper_sentinel.cli:main"]},
)
