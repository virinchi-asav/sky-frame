"""Fake Groq client shapes shared across tests that exercise LLM orchestration
(pace_prediction, suggestions) without a live API key or network call."""

import json


class FakeToolCall:
    def __init__(self, id_, name, arguments):
        self.id = id_
        self.function = FakeFunction(name, arguments)


class FakeFunction:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = json.dumps(arguments)


class FakeMessage:
    def __init__(self, content, tool_calls):
        self.content = content
        self.tool_calls = tool_calls


class FakeChoice:
    def __init__(self, message):
        self.message = message


class FakeResponse:
    def __init__(self, message):
        self.choices = [FakeChoice(message)]


class FakeCompletions:
    def __init__(self, scripted_responses):
        self._responses = list(scripted_responses)
        self.calls = 0
        self.last_kwargs = None

    def create(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        return self._responses.pop(0)


class FakeChat:
    def __init__(self, completions):
        self.completions = completions


class FakeGroqClient:
    def __init__(self, scripted_responses):
        self.chat = FakeChat(FakeCompletions(scripted_responses))
