"""Deliberately simple lab fixture. No network and no real AI."""
from report_jobs import sandbox_config


def pair_key(loss, lv, found, fv):
    sandbox_config()
    return loss, lv, found, fv


def compare_text(query, choices):
    sandbox_config()
    words = set(query.casefold().split())
    return [label for label, text in choices.items() if words.intersection(text.casefold().split())]
