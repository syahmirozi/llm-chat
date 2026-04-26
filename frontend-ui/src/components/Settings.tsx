'use client';

import { useState, useEffect } from 'react';

export type Provider = 'openai' | 'openrouter' | 'anthropic';

interface SettingsProps {
  isOpen: boolean;
  onClose: () => void;
  currentProvider: Provider;
  onProviderChange: (provider: Provider) => void;
  apiKeys: Record<Provider, string>;
  onApiKeyChange: (provider: Provider, key: string) => void;
}

const PROVIDER_CONFIGS = {
  openai: {
    name: 'OpenAI',
    models: ['gpt-4', 'gpt-3.5-turbo', 'gpt-4-turbo'],
    placeholder: 'sk-...',
  },
  openrouter: {
    name: 'OpenRouter',
    models: ['anthropic/claude-3.5-sonnet', 'openai/gpt-4', 'meta-llama/llama-3.1-405b-instruct'],
    placeholder: 'sk-or-v1-...',
  },
  anthropic: {
    name: 'Anthropic',
    models: ['claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 'claude-3-sonnet-20240229'],
    placeholder: 'sk-ant-...',
  },
};

export function Settings({
  isOpen,
  onClose,
  currentProvider,
  onProviderChange,
  apiKeys,
  onApiKeyChange,
}: SettingsProps) {
  const [localApiKeys, setLocalApiKeys] = useState(apiKeys);

  useEffect(() => {
    setLocalApiKeys(apiKeys);
  }, [apiKeys]);

  const handleSave = () => {
    Object.entries(localApiKeys).forEach(([provider, key]) => {
      onApiKeyChange(provider as Provider, key);
    });
    onClose();
  };

  const handleApiKeyChange = (provider: Provider, value: string) => {
    setLocalApiKeys(prev => ({ ...prev, [provider]: value }));
  };

  if (!isOpen) return null;

  return (
    <div className="settings-overlay" onClick={onClose}>
      <div className="settings-modal" onClick={e => e.stopPropagation()}>
        <div className="settings-header">
          <h2>Settings</h2>
          <button className="settings-close" onClick={onClose}>×</button>
        </div>

        <div className="settings-content">
          <div className="setting-group">
            <label className="setting-label">AI Provider</label>
            <div className="provider-options">
              {Object.entries(PROVIDER_CONFIGS).map(([key, config]) => (
                <button
                  key={key}
                  className={`provider-option ${currentProvider === key ? 'active' : ''}`}
                  onClick={() => onProviderChange(key as Provider)}
                >
                  {config.name}
                </button>
              ))}
            </div>
          </div>

          <div className="setting-group">
            <label className="setting-label">API Keys</label>
            <div className="api-keys">
              {Object.entries(PROVIDER_CONFIGS).map(([key, config]) => (
                <div key={key} className="api-key-input">
                  <label className="api-key-label">{config.name}</label>
                  <input
                    type="password"
                    placeholder={config.placeholder}
                    value={localApiKeys[key as Provider]}
                    onChange={(e) => handleApiKeyChange(key as Provider, e.target.value)}
                    className="api-key-field"
                  />
                </div>
              ))}
            </div>
            <div className="api-key-note">
              API keys are stored locally in your browser and never sent to our servers.
            </div>
          </div>
        </div>

        <div className="settings-footer">
          <button className="settings-save" onClick={handleSave}>
            Save Settings
          </button>
        </div>
      </div>
    </div>
  );
}