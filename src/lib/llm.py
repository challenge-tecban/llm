import os
from dotenv import load_dotenv
from dataclasses import dataclass
from typing import Callable, Dict, Any, List, Optional, Union

from langchain_openai import ChatOpenAI
from langchain.prompts import PromptTemplate,ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import Runnable


load_dotenv()

class LLM:
    def __init__(self, model_name: str, temperature: float = 0.2, api_key: Optional[str] = None, max_tokens: Optional[int] = None, request_timeout: Optional[int] = None):
        api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise EnvironmentError("environment variable OPENAI_API_KEY is required but not set.")
        kwargs = {
            "model_name": model_name,
            "temperature": temperature,
            "api_key": api_key,
        }
        if max_tokens is not None:
            # langchain-openai forwards this to OpenAI as max_completion_tokens on new SDKs
            kwargs["max_tokens"] = max_tokens
        if request_timeout is not None:
            # Set timeout for OpenAI API requests
            kwargs["timeout"] = request_timeout
        self.client = ChatOpenAI(**kwargs)


    def str_chain(self, prompt: Union[PromptTemplate, ChatPromptTemplate]) -> Runnable:
        """
        Monta um chain simples: Prompt -> LLM -> String.
        Funciona com PromptTemplate (texto) e ChatPromptTemplate (mensagens).
        """
        return prompt | self.client | StrOutputParser()

@dataclass
class ChainStep:
    name: str
    prompt: Union[PromptTemplate, ChatPromptTemplate]
    input_vars: List[str]
    output_key: Optional[str] = None
    preprocess: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None
    postprocess: Optional[Callable[[str, Dict[str, Any]], Any]] = None

    def build_runnable(self, llm: LLM) -> Runnable:
        """
           Builds a runnable for this step.
           This method creates a runnable that combines the prompt with the LLM client.
            If the prompt is a ChatPromptTemplate, it will be used as is.
        """
        return llm.str_chain(self.prompt)
    
    def prepare_inputs(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
            Prepares the inputs for the prompt by extracting the required variables from the context.
            If `preprocess` is defined, it will be applied to the context before extracting the variables.
            Raises KeyError if any of the required input variables are missing in the context.
        """
        if context is None:
            context = {}
        if self.preprocess:
            context = self.preprocess(context)
        missing = [v for v in self.input_vars if v not in context]
        if missing:
            raise KeyError(f"[{self.name}] variables is missing in context: {missing}")
        return {k: context[k] for k in self.input_vars}
    
class SequentialChain:
    def __init__(self, llm: LLM, steps: List[ChainStep]):
        if not steps:
            raise ValueError("It is required to provide at least one step in the chain.")
        self.llm = llm
        self.steps = steps
        # valida sobreposição de outputs? (opcional)
        # outputs = [s.output_key for s in steps]
        # if len(outputs) != len(set(outputs)): ...

    def invoke(self, initial_context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes the chain sequentially, passing the output of each step as input to the next.
        The initial context is provided as input to the first step.
        Each step's output is stored in the context under the step's output_key.
        If a step does not define an output_key, its output is not stored in the context
        """
        context = initial_context  # cópia para não mutar a entrada
        for step in self.steps:
            runnable = step.build_runnable(self.llm)
            prompt_inputs = step.prepare_inputs(context)
            raw_output = runnable.invoke(prompt_inputs)
            value = step.postprocess(raw_output, context) if step.postprocess else raw_output
            context[step.output_key] = value
        return context