#!/usr/bin/env python3
"""Utilities for parsing JSON from text output."""

import json
import re
import logging

# Configure logging
logger = logging.getLogger(__name__)


def _find_object_end(text, start):
    """Return the index of the brace closing the object that opens at ``start``.

    Braces inside JSON string literals are ignored. Returns None when the
    object is never closed.
    """
    depth = 0
    in_string = False
    escaped = False
    for i in range(start, len(text)):
        char = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return i
    return None


def extract_json_from_text(text):
    """
    Extract JSON object from text, looking in various formats and locations.
    
    Args:
        text: The text that may contain JSON
        
    Returns:
        dict: Parsed JSON object if found, None otherwise
    """
    try:
        # First, try to extract JSON from markdown code blocks (with or without language tag)
        json_matches = [
            re.search(r'```json\s*(.*?)\s*```', text, re.DOTALL),
            re.search(r'```\s*(\{.*?\})\s*```', text, re.DOTALL)
        ]
        
        for json_match in json_matches:
            if json_match:
                try:
                    return json.loads(json_match.group(1))
                except json.JSONDecodeError:
                    continue
        
        # If no JSON found in code blocks, try to find JSON objects anywhere in the text.
        # The scan is string-aware, so braces inside string values (a code snippet such
        # as "app.get('/', (req, res) => {") do not unbalance it, and a stray brace in
        # surrounding prose does not stop it. A balanced but invalid object is skipped
        # whole, so a fragment nested inside it is never returned on its own.
        pos = text.find('{')
        while pos != -1:
            end = _find_object_end(text, pos)
            if end is None:
                # Unclosed brace (likely prose); try the next one.
                pos = text.find('{', pos + 1)
                continue
            try:
                return json.loads(text[pos:end + 1])
            except json.JSONDecodeError:
                pos = text.find('{', end + 1)
    except Exception:
        pass
    
    return None


def parse_json_with_fallbacks(text, error_context=""):
    """
    Parse JSON from text with multiple fallback strategies and error handling.
    
    Args:
        text: The text to parse
        error_context: Context string for error messages
        
    Returns:
        tuple: (success, result) where result is either the parsed JSON dict or error info
    """
    try:
        # First, try direct JSON parsing
        return True, json.loads(text)
    except json.JSONDecodeError:
        pass
    
    # Try extracting JSON from text
    extracted_json = extract_json_from_text(text)
    if extracted_json:
        return True, extracted_json
    
    # If all parsing failed, return error info
    error_msg = "Failed to parse JSON"
    if error_context:
        error_msg = f"{error_context}: {error_msg}"
    
    logger.error(f"{error_msg}. Raw output: {repr(text)}")
    return False, {"error": f"Invalid JSON response -- raw output: {repr(text)}"}