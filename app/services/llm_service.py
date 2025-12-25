"""
LLM Service - Abstraction layer for easy LLM provider switching
Supports: Groq (Llama 3.3 70B), Google Gemini, and easy addition of new providers
"""

from typing import Optional, Dict, Any
from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser
import logging
import os

logger = logging.getLogger(__name__)


class LLMService:
    """
    Flexible LLM service that supports multiple providers
    Switch providers by changing environment variable: LLM_PROVIDER
    """
    
    def __init__(self, provider: Optional[str] = None, **kwargs):
        """
        Initialize LLM service with specified provider
        
        Args:
            provider: 'groq', 'gemini', or None (uses env variable)
            **kwargs: Additional provider-specific arguments
        """
        self.provider = provider or os.getenv("LLM_PROVIDER", "groq").lower()
        self.llm = self._initialize_llm(**kwargs)
        logger.info(f"✅ LLM Service initialized with provider: {self.provider}")
    
    def _initialize_llm(self, **kwargs) -> BaseChatModel:
        """Initialize the appropriate LLM based on provider"""
        
        if self.provider == "groq":
            return self._init_groq(**kwargs)
        elif self.provider == "gemini":
            return self._init_gemini(**kwargs)
        else:
            raise ValueError(f"Unsupported LLM provider: {self.provider}")
    
    def _init_groq(self, **kwargs) -> BaseChatModel:
        """Initialize Groq LLM (Llama 3.3 70B)"""
        try:
            from langchain_groq import ChatGroq
            from app.core.config import settings
            
            api_key = settings.GROQ_API_KEY
            if not api_key:
                raise ValueError("GROQ_API_KEY not configured in settings")
            
            model = kwargs.get("model", settings.GROQ_MODEL)
            temperature = kwargs.get("temperature", settings.LLM_TEMPERATURE)
            max_tokens = kwargs.get("max_tokens", settings.LLM_MAX_TOKENS)
            
            llm = ChatGroq(
                api_key=api_key,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens
            )
            
            logger.info(f"✅ Groq initialized with model: {model}")
            return llm
            
        except ImportError:
            logger.error("❌ langchain-groq not installed. Install with: pip install langchain-groq")
            raise
        except Exception as e:
            logger.error(f"❌ Failed to initialize Groq: {e}")
            raise
    
    def _init_gemini(self, **kwargs) -> BaseChatModel:
        """Initialize Google Gemini LLM"""
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            from app.core.config import settings
            
            api_key = settings.GOOGLE_API_KEY
            if not api_key:
                raise ValueError("GOOGLE_API_KEY not configured in settings")
            
            model = kwargs.get("model", "gemini-2.0-flash-exp")
            temperature = kwargs.get("temperature", settings.LLM_TEMPERATURE)
            
            llm = ChatGoogleGenerativeAI(
                model=model,
                google_api_key=api_key,
                temperature=temperature
            )
            
            logger.info(f"✅ Gemini initialized with model: {model}")
            return llm
            
        except ImportError:
            logger.error("❌ langchain-google-genai not installed")
            raise
        except Exception as e:
            logger.error(f"❌ Failed to initialize Gemini: {e}")
            raise
    
    def invoke(self, prompt: str) -> str:
        """
        Invoke the LLM with a prompt
        
        Args:
            prompt: The prompt string
            
        Returns:
            The LLM response as string
        """
        try:
            response = self.llm.invoke(prompt)
            return response.content if hasattr(response, 'content') else str(response)
        except Exception as e:
            logger.error(f"❌ LLM invocation failed: {e}")
            raise
    
    def invoke_with_parser(self, prompt: str, parser: JsonOutputParser) -> Dict[str, Any]:
        """
        Invoke LLM and parse JSON response
        
        Args:
            prompt: The prompt string
            parser: JsonOutputParser instance
            
        Returns:
            Parsed JSON response
        """
        try:
            response = self.llm.invoke(prompt)
            content = response.content if hasattr(response, 'content') else str(response)
            return parser.parse(content)
        except Exception as e:
            logger.error(f"❌ LLM invocation with parser failed: {e}")
            raise
    
    def get_provider_info(self) -> Dict[str, str]:
        """Get information about current provider"""
        return {
            "provider": self.provider,
            "model": getattr(self.llm, "model_name", "unknown"),
            "status": "active"
        }


# Singleton instance for easy import
_llm_service_instance = None


def get_llm_service(provider: Optional[str] = None, **kwargs) -> LLMService:
    """
    Get or create LLM service instance
    
    Args:
        provider: LLM provider ('groq', 'gemini', or None for env default)
        **kwargs: Additional provider-specific arguments
        
    Returns:
        LLMService instance
    """
    global _llm_service_instance
    
    if _llm_service_instance is None:
        _llm_service_instance = LLMService(provider=provider, **kwargs)
    
    return _llm_service_instance


# Example usage:
"""
# Use Groq (default)
llm = get_llm_service()
response = llm.invoke("Generate 5 MCQs about Python")

# Use Gemini
llm = get_llm_service(provider="gemini")
response = llm.invoke("Generate 5 MCQs about Python")

# With custom parameters
llm = get_llm_service(provider="groq", temperature=0.5, max_tokens=4096)
"""
