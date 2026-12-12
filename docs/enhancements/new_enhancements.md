## 1\. Social Media Platform Integration

- Add support for Instagram alongside existing supported platforms.
- Allow users to publish videos directly to Instagram.
- Support uploading, updating metadata, and managing content across all supported providers.
- Add an option to re-upload previously generated videos to YouTube, Instagram, or other supported platforms.
- Allow users to update titles, descriptions, tags, and other metadata before publishing or re-uploading.

## 2\. Video and Audio Generation Settings

- Add configurable video duration settings.
- Allow users to specify the desired video length.
- Support separate duration settings for YouTube Shorts and regular videos.
- Add video resolution selection, including:
  - 1080p
  - 2K
  - 4K
  - 8K
  - Other resolutions supported by the selected AI model.
- Add support for different channel types:
  - **Faceless Channel:** Generate videos without showing a person or host.
  - **Music-Only Channel:** Generate music without video content.
- For music-only channels, allow users to configure the desired music duration.
- Allow users to select fonts for text displayed in each channel.

## 3\. Vector Database and Duplicate Story Prevention

- Integrate our existing vector database throughout the platform.
- Use the vector database to identify and prevent duplicate or highly similar stories from being generated.
- Before generating a new story, compare it against previously generated and stored stories.
- Detect duplicate plots, storylines, characters, and substantially similar story content.
- Store previously generated stories and their relevant metadata in the vector database.
- Use similarity searches to avoid generating repetitive content.
- Ensure the system maintains story uniqueness while allowing users to generate multiple stories within the same niche or theme.

**Important:** The goal is to prevent duplicate story generation, not to prevent users from creating multiple stories within the same niche.

## 4\. Credentials and Authentication Management

Create a dedicated UI page to verify all configured credentials and integrations.

Display the authentication status of every connected provider, including:

- Whether credentials are configured correctly.
- Whether authentication is successful.
- Whether an integration has expired or failed.
- Whether additional configuration or authorization is required.

Additional requirements:

- Provide an option to test each integration individually.
- Display clear success and failure messages.
- Provide guidance for resolving authentication errors.

## 5\. Settings Improvements and Documentation

- Add a search feature to the Settings page so users can quickly find configuration options.
- Provide documentation for every script in the platform.
- Each script should include:
  - Its purpose.
  - How it works.
  - Required inputs and outputs.
  - Dependencies.
  - Configuration instructions.
  - Execution instructions.
  - Common errors and troubleshooting guidance.

## 6\. Google Drive Storage and Local File Cleanup

- Once a video and its associated assets have been successfully uploaded to Google Drive, remove the corresponding local files.
- Clean up associated local files, including:
  - Images.
  - Scripts.
  - Generated videos.
  - Temporary files.
  - Other generated assets.
- Maintain Google Drive links for all uploaded content so users can access their files.
- If uploaded content still exists locally, display an option to delete the local files.
- Only allow local file deletion after confirming that the corresponding content has been successfully uploaded to Google Drive.
- Never delete local files if the Google Drive upload has failed or is incomplete.
- Ensure the system verifies file integrity and upload completion before performing cleanup.

## 7\. Channel Creation and Branding

- When creating a channel, provide an option to automatically generate a channel brand image using an available AI image-generation model.
- Add separate settings to configure the AI model and image-generation preferences for channel branding.
- Allow users to choose whether they want to generate a channel image during channel creation.
- If a channel does not have a brand image, provide an option to generate one later.
- Allow users to upload or generate channel-specific branding assets.
- Add the channel's brand image as the first frame of every generated video.
- Add a subscribe image or subscribe screen as the final frame of every generated video.

## 8\. Video Management Page

- Fix the video progress-tracking issue where progress bars display incorrect statuses after refreshing the page.
- Ensure progress information is persisted and accurately restored after page reloads.
- Add filtering options to the Videos page, similar to the existing Stories page.
- Add pagination to the Videos page and other pages wherever large amounts of data create lengthy scrolling.
- Ensure filters, pagination, and sorting work together correctly.

## 9\. Custom Niches and Niche Research

- Allow users to enter their own custom niche on the Niches page.
- Use AI to suggest suitable and relevant channel names based on the submitted niche.
- Perform AI-powered research on the submitted niche.
- Provide insights and recommendations based on the research.
- Generate or assign an image to each selected niche.
- Allow users to customize the font used for text in each channel.

## 10\. Content Compliance and Safety Checks

Before uploading any content to YouTube, Instagram, or other supported providers, introduce an additional mandatory compliance-checking step.

The system should analyze all content before publishing, including:

- Video content.
- Images and thumbnails.
- Video frames.
- Titles.
- Descriptions.
- Tags and metadata.
- External links included in descriptions.
- Other associated content and assets.

The compliance system should:

- Detect and block pornography, sexually explicit content, and prohibited material.
- Detect inappropriate or prohibited external links, including adult-content URLs.
- Check content against the individual platform's policies.
- Identify potential policy violations before uploading.
- Prevent publishing when content fails compliance checks.
- Provide a clear explanation of detected issues and allow users to correct them.
- Allow users to review compliance results before proceeding with publishing.

## 11\. Video Strike and Violation Reporting

- Add an option to report videos that receive strikes, restrictions, removals, or other policy violations on YouTube and other supported platforms.
- When a user reports a violation, trigger an AI-powered analysis.
- Analyze the video, metadata, description, links, images, and other relevant information to identify possible reasons for the violation.

Generate a detailed report containing:

- The reported issue.
- Possible reasons for the strike or restriction.
- Relevant platform policies.
- Recommended corrections.
- Preventive measures for future content.

Additional requirements:

- Attach and save the generated report to the corresponding video.
- Store violation details and analysis in our vector database.
- Use historical violation data to identify similar risks.
- Apply lessons from previous violations to prevent recurring issues in future generations.

## 12\. AI Model and Provider Management

Create a centralized model and provider selection system that gives users access to available AI models.

Organize model selection by category so users only see relevant models.

### Required Categories

- **Image Generation:** Display image-generation models only.
- **Video Generation:** Display video-generation models only.
- **Text Generation:** Display language and text-generation models only.
- **Audio Generation:** Display audio and music-generation models only.
- **Voice Generation:** Display text-to-speech and voice-generation models only.
- **Other Providers:** Display relevant supported providers and integrations.

### Additional Requirements

- List available providers and their supported models.
- Allow users to select different models for different generation tasks.
- Provide centralized model configuration settings.
- Display relevant model information, including provider and supported capabilities.
- Add an admin-only option to refresh the model and provider database.
- Allow administrators to retrieve newly released models and update the available model list.
- Ensure newly discovered models are categorized correctly and made available for selection when supported.
- Avoid hardcoding model names wherever possible.
- Dynamically manage model availability through the provider/model configuration system.

## 13\. Story Upload, Analysis, and Improvement

Add an option to upload an existing story file.

When a story is uploaded and submitted, automatically trigger AI-powered story analysis.

### Story Analysis

Analyze the uploaded story for:

- Grammar and spelling mistakes.
- Plot inconsistencies.
- Character development issues.
- Structural problems.
- Pacing and storytelling issues.
- Continuity errors.
- Repetitive content.
- Duplicate or highly similar storylines.
- Other narrative weaknesses.

### Story Improvement

- Generate a detailed analysis report identifying problems and suggesting improvements.
- Provide an option to automatically correct identified issues.
- Allow AI to rewrite and improve the uploaded story while preserving its original intent.
- Allow users to generate a complete improved story based on the uploaded file.
- Provide an option to review and approve the revised story before using it for content generation.
- Save the original story and revised version separately so users can compare them.

## 14\. Additional Development Expectations

These requirements should be followed throughout implementation.

### 14.1 Modular Architecture

Keep features modular and reusable rather than duplicating logic across different pages or providers.

### 14.2 Persistent State

Ensure generation statuses, progress bars, authentication states, and uploaded-file information remain accurate after page refreshes.

### 14.3 Error Handling

Provide meaningful error messages and recovery options for:

- Failed uploads.
- Authentication issues.
- Generation failures.
- Publishing errors.
- AI provider failures.
- Google Drive synchronization issues.

### 14.4 Scalability

Use pagination, efficient database queries, background processing, and asynchronous operations wherever necessary.

### 14.5 AI Model Flexibility

Avoid hardcoding model names. Model availability should be dynamically managed through the provider/model configuration system.

### 14.6 Data Safety

Never delete local files until cloud uploads have been verified successfully.

### 14.7 Compliance First

Every publishing workflow must pass the appropriate platform-specific compliance checks before content is uploaded.

### 14.8 Consistent UI/UX

Maintain a consistent design and user experience across all pages and features.

### 14.9 Vector Database Integration

Use historical data and similarity searches to improve content quality, avoid duplicate stories, and prevent recurring policy violations.

### 14.10 Testing

Add appropriate tests for all new features and verify that existing functionality is not broken.

---

# Overall Objective

Enhance the platform into a comprehensive AI-powered content creation and publishing system that supports multiple social media platforms, flexible AI model selection, automated content generation, channel branding, intelligent story analysis, compliance monitoring, and reliable cloud storage management.

The platform should be scalable, modular, user-friendly, and capable of adapting to newly released AI models and evolving social media platform requirements.

All new functionality must integrate with the existing architecture, database, vector database, and UI without breaking existing features.

Add the following as Section 15 to your `platform-enhancement-requirements.md` file.

Writing

## 15\. E2E Testing Improvements and Test Performance Optimization

Improve the existing testing infrastructure to make tests faster, more reliable, maintainable, and easier to execute.

### 15.1 Review Existing Test Infrastructure

- Review all existing unit, integration, and end-to-end (E2E) tests.
- Identify slow, redundant, flaky, and unnecessary test cases.
- Identify tests that can be moved from browser-based E2E testing to React Testing Library (RTL) with Jest.
- Avoid using browser-based E2E tests for functionality that can be reliably tested at the component or integration level.

### 15.2 Migrate Suitable Tests to RTL and Jest

- Wherever possible, migrate existing web UI test cases to React Testing Library (RTL) and Jest.
- Prioritize testing:
  - React components.
  - UI interactions.
  - Forms and validations.
  - Navigation behavior.
  - Conditional rendering.
  - State management.
  - API request handling.
  - Error and loading states.
  - User workflows that do not require a real browser.
- Follow RTL best practices by testing components from the user's perspective rather than relying on implementation details.
- Use appropriate mocks for external APIs, services, and dependencies.
- Avoid unnecessary component rendering and repeated setup operations.

### 15.3 Optimize E2E Test Coverage

- Keep browser-based E2E tests only for critical workflows that require real browser behavior.
- Prioritize workflows such as:
  - User authentication.
  - Channel creation.
  - Story creation and generation.
  - Video generation workflows.
  - Google Drive uploads.
  - YouTube and Instagram publishing.
  - Critical integrations and authentication flows.
- Avoid duplicating test coverage between RTL/Jest and browser-based E2E tests.
- Use E2E tests to verify important end-to-end functionality rather than testing every individual UI interaction.

### 15.4 Improve Test Execution Speed

- Ensure the complete test suite does not take unnecessarily long to execute.
- Identify and optimize slow-running tests.
- Run independent tests in parallel wherever possible.
- Avoid unnecessary network requests and external service dependencies during automated tests.
- Use mocks, fixtures, and reusable test data where appropriate.
- Avoid repeated database setup and teardown when it is not necessary.
- Optimize test initialization and cleanup.
- Remove obsolete and duplicate test cases.

### 15.5 Improve Test Reliability

- Eliminate flaky tests and inconsistent test results.
- Avoid arbitrary sleep and timeout operations.
- Use proper asynchronous testing and reliable waiting strategies.
- Ensure tests are isolated and do not depend on execution order.
- Clean up mocks, timers, and test data appropriately.
- Ensure tests produce meaningful error messages when failures occur.

### 15.6 Testing Architecture and CI/CD

- Organize tests into clear categories:
  - Unit tests.
  - Component tests.
  - Integration tests.
  - E2E tests.
- Configure separate commands to execute each category.
- Ensure fast unit and component tests can run independently of the full E2E suite.
- Run critical tests as part of the CI/CD pipeline.
- Provide clear test execution and reporting summaries.
- Track test execution time and identify regressions in performance.

### 15.7 Testing Performance Goals

- Reduce overall test execution time without sacrificing meaningful test coverage.
- Prefer RTL/Jest for tests that do not require browser automation.
- Keep E2E tests focused on critical user journeys.
- Avoid introducing unnecessary testing dependencies.
- Establish baseline execution times and continuously improve them.

**Important:** Do not blindly migrate every E2E test to RTL/Jest. Evaluate each test case and choose the most appropriate testing approach while preserving critical end-to-end coverage.

### Expected Outcome

A faster, more reliable, and maintainable testing infrastructure that provides strong coverage, minimizes redundant browser automation, reduces CI/CD execution time, and makes development feedback significantly faster.

Additional instruction: Before making changes, audit the existing test suite and provide a summary of which tests should remain E2E, which should migrate to RTL/Jest, and the expected performance improvements.
