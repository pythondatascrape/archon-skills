"""Fixtures for show-code: a small project with Python, TypeScript, Go and Markdown files."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "show-code"

PY = '''"""Module doc."""
import os

LIMIT = 5


def helper(x):
    return x + 1


@decorator
def decorated(a,
              b):
    """Two lines."""
    return a * b


class Store:
    """A store."""

    def get(self, key):
        return key

    async def put(self, key, value):
        self.value = value
        return None


def get(key):
    return "module-level get"
'''

TS = '''import { x } from "./x";

export const LIMIT = 5;

export function parse(text: string): number {
  if (text === "{") {
    return 1;
  }
  return 2;
}

export interface Shape {
  name: string;
}

export type Id = string;

export class Loader {
  load(path: string) {
    return path;
  }
}

const handler = async (req: Request) => {
  return { ok: true };
};
'''

GO = '''package store

type Store struct {
	n int
}

func New() *Store {
	return &Store{}
}

func (s *Store) Get(key string) string {
	if key == "}" {
		return ""
	}
	return key
}
'''

MD = '''# Phase 15

Intro.

## 1. Objective

Text one.

### 1.1 Detail

Detail text.

## C-02 — Authentication

Auth text.

## 2. Requirements

Req text.
'''


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "src" / "store.py").write_text(PY)
    (root / "src" / "loader.ts").write_text(TS)
    (root / "src" / "store.go").write_text(GO)
    (root / "docs").mkdir()
    (root / "docs" / "phase.md").write_text(MD)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    return root


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "show_code.py"), *args], cwd=root,
                          capture_output=True, text=True)
