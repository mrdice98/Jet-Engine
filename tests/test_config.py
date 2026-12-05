"""Tests for JET ENGINE configuration system."""

import tempfile
import os
from pathlib import Path

from jet_engine.config import (
    AgentConfig,
    ProviderConfig,
    ToolConfig,
    MemoryConfig,
    LoggingConfig,
    SecurityConfig,
    SessionConfig,
    ContextConfig,
    OrchestratorConfig,
    load_config,
    create_agent_config,
)


def test_provider_config():
    """Test provider configuration."""
    config = ProviderConfig(
        name="test",
        api_key="test-key",
        base_url="https://api.example.com",
        default_model="test-model",
    )
    assert config.api_key == "test-key"
    assert config.base_url == "https://api.example.com"
    assert config.default_model == "test-model"


def test_agent_config_creation():
    """Test agent configuration creation."""
    config = create_agent_config(
        agent_id="test-agent",
        name="Test Agent",
        system_instructions="You are a test agent.",
        default_provider="openai",
        default_model="gpt-4o",
    )
    
    assert config.agent_id == "test-agent"
    assert config.name == "Test Agent"
    assert config.system_instructions == "You are a test agent."
    assert config.default_provider == "openai"
    assert config.default_model == "gpt-4o"
    assert "openai" in config.providers


def test_agent_config_validation():
    """Test agent configuration validation."""
    config = create_agent_config(
        agent_id="test-agent",
        name="Test Agent",
        system_instructions="Test",
        default_provider="openai",
        default_model="gpt-4o",
    )
    
    errors = config.validate()
    assert len(errors) == 0


def test_agent_config_missing_provider():
    """Test validation catches missing provider."""
    config = AgentConfig(
        agent_id="test",
        name="Test",
        system_instructions="Test",
        default_provider="nonexistent",
        providers={},
    )
    
    errors = config.validate()
    assert any("At least one provider must be configured" in e for e in errors)


def test_load_yaml_config():
    """Test loading YAML configuration."""
    yaml_content = """
agent_id: "yaml-test"
name: "YAML Test Agent"
system_instructions: "Test from YAML"
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "OPENAI_API_KEY"
    default_model: "gpt-4o"
"""
    
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write(yaml_content)
        temp_path = f.name
    
    try:
        config = load_config(temp_path)
        assert config.agent_id == "yaml-test"
        assert config.name == "YAML Test Agent"
        assert config.default_provider == "openai"
        assert "openai" in config.providers
    finally:
        os.unlink(temp_path)


def test_load_toml_config():
    """Test loading TOML configuration."""
    toml_content = '''
agent_id = "toml-test"
name = "TOML Test Agent"
system_instructions = "Test from TOML"
default_provider = "anthropic"
default_model = "claude-3-5-sonnet-20241022"

[providers.anthropic]
api_key_env = "ANTHROPIC_API_KEY"
default_model = "claude-3-5-sonnet-20241022"
'''
    
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml_content)
        temp_path = f.name
    
    try:
        config = load_config(temp_path)
        assert config.agent_id == "toml-test"
        assert config.name == "TOML Test Agent"
        assert config.default_provider == "anthropic"
        assert "anthropic" in config.providers
    finally:
        os.unlink(temp_path)


def test_config_env_substitution():
    """Test environment variable substitution."""
    os.environ["TEST_API_KEY"] = "secret-key-123"
    
    yaml_content = """
agent_id: "env-test"
name: "Env Test Agent"
system_instructions: "Test"
default_provider: "openai"
default_model: "gpt-4o"
providers:
  openai:
    api_key_env: "TEST_API_KEY"
    default_model: "gpt-4o"
"""
    
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write(yaml_content)
        temp_path = f.name
    
    try:
        config = load_config(temp_path)
        provider = config.get_provider("openai")
        assert provider.api_key == "secret-key-123"
    finally:
        os.unlink(temp_path)
        del os.environ["TEST_API_KEY"]


def test_config_to_dict():
    """Test config serialization."""
    config = create_agent_config(
        agent_id="serialize-test",
        name="Serialize Test",
        system_instructions="Test",
        default_provider="openai",
    )
    
    data = config.to_dict()
    assert data["agent_id"] == "serialize-test"
    assert data["name"] == "Serialize Test"
    assert data["default_provider"] == "openai"
    assert "openai" in data["providers"]


def test_config_save():
    """Test config saving."""
    config = create_agent_config(
        agent_id="save-test",
        name="Save Test",
        system_instructions="Test",
        default_provider="openai",
        default_model="gpt-4o",
    )
    
    with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as f:
        temp_path = f.name
    
    try:
        config.save(temp_path)
        loaded = load_config(temp_path)
        assert loaded.agent_id == "save-test"
        assert loaded.name == "Save Test"
    finally:
        os.unlink(temp_path)


if __name__ == "__main__":
    test_provider_config()
    test_agent_config_creation()
    test_agent_config_validation()
    test_agent_config_missing_provider()
    test_load_yaml_config()
    test_load_toml_config()
    test_config_env_substitution()
    test_config_to_dict()
    test_config_save()
    print("All tests passed!")