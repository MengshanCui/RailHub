import axios from 'axios';

export interface ChatStyleConfig {
  primaryColor?: string;
  secondaryColor?: string;
  windowBackground?: string;
  userBubble?: string;
  assistantBubble?: string;
  userTextColor?: string;
  assistantTextColor?: string;
  avatar?: {
    user?: string;
    assistant?: string;
  };
  helpButtonBackground?: string;
  helpButtonTextColor?: string;
  helpButtonFont?: string;
  presetButtonBackground?: string;
  presetButtonTextColor?: string;
  presetButtonHoverBackground?: string;
  fontFamily?: string;
}

export interface ChatSettings {
  companyContext: string;
    isPreview?: boolean; // New prop to determine if it's in preview mode
  
    primaryColor?: string;
    secondaryColor?: string;
    windowBackground?: string;
    userBubble?: string;
    assistantBubble?: string;
    userTextColor?: string; // Customizable user text color
    assistantTextColor?: string; // Customizable assistant text color
    avatar?: {
      user?: string;
      assistant?: string;
    };
    helpButtonBackground?: string; // Independent help button background color
    helpButtonTextColor?: string; // Independent help button text color
    helpButtonFont?: string; // Independent help button font style
    presetButtonBackground?: string; // Customizable preset button background color
    presetButtonTextColor?: string; // Customizable preset button text color
    presetButtonHoverBackground?: string; // Customizable preset button hover background color
    fontFamily?: string; // Global font type
    nameColor?: string; // Customizable name color
    
    headerTitle?: string; // Customizable header title
    minimizedTitle?: string; // Customizable minimized title
    helpButtonText?: string; // Customizable help button text
    presetQuestions?: string[]; // Full preset questions
    presetQuestionAbbreviations?: string[]; // Abbreviations for preset questions
    inputPlaceholder?: string; // Customizable input placeholder
    sendButtonText?: string; // Customizable send button text
    stopButtonText?: string; // Customizable stop button text
    WaitingText?: string; // Customizable waiting text
    userName?: string; // Customizable user name
    assistantName?: string; // Customizable assistant name
    companyName?: string; // Customizable company name
    initialMessages?: ChatMessage[]; // Initial messages to display
    hidePresetOnSend?: boolean; // New prop to control preset button visibility
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: number;
  status: 'delivered' | 'sending' | 'failed' | 'receiving'; // Ensure consistency with `auth`
}

export const chatSettingsAPI = {
  // Fetch chat settings for a specific company context
  getChatSettings: async (companyContext: string): Promise<ChatSettings> => {
    const BASE_URL = `http://localhost:8000/${companyContext}/files/chat-settings`;
    const response = await axios.get(BASE_URL);
    return response.data;
  },

  // Update chat settings for a specific company context
  updateChatSettings: async (companyContext: string, settings: Partial<ChatSettings>): Promise<void> => {
    const BASE_URL = `http://localhost:8000/${companyContext}/files/chat-settings`;
    await axios.put(BASE_URL, settings);
  },
};
