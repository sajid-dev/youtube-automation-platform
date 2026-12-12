# Feature Specification: AI Model and Provider Management

**Feature ID**: 030 · **Status**: Specified, not clarified or planned · **Depends on**: 002, 015

**Source**: section 12 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

Provider, model and parameters are settings (`provider_configs`), with the model typed as text. There is no model list or refresh.

## Requirements

Create a centralized model and provider selection system that gives users access to available AI models.

Organize model selection by category so users only see relevant models.

#### Required Categories

- **FR-3001**: **Image Generation:** Display image-generation models only.
- **FR-3002**: **Video Generation:** Display video-generation models only.
- **FR-3003**: **Text Generation:** Display language and text-generation models only.
- **FR-3004**: **Audio Generation:** Display audio and music-generation models only.
- **FR-3005**: **Voice Generation:** Display text-to-speech and voice-generation models only.
- **FR-3006**: **Other Providers:** Display relevant supported providers and integrations.

#### Additional Requirements

- **FR-3007**: List available providers and their supported models.
- **FR-3008**: Allow users to select different models for different generation tasks.
- **FR-3009**: Provide centralized model configuration settings.
- **FR-3010**: Display relevant model information, including provider and supported capabilities.
- **FR-3011**: Add an admin-only option to refresh the model and provider database.
- **FR-3012**: Allow administrators to retrieve newly released models and update the available model list.
- **FR-3013**: Ensure newly discovered models are categorized correctly and made available for selection when supported.
- **FR-3014**: Avoid hardcoding model names wherever possible.
- **FR-3015**: Dynamically manage model availability through the provider/model configuration system.

## To clarify before planning

- Which providers expose a model list API? Where they do not, the list is maintained by hand.
- A new model needs a price row before the budget guard will allow it.
