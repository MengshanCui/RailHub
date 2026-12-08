import React, { FC, useState, useEffect } from 'react';
import { Box, TextField, Typography, Button } from '@mui/material';
import FloatingChatWindow, { FloatingChatWindowProps } from '../../../components/common/ChatWindow';
import { chatSettingsAPI, ChatMessage } from '../../../api/chatSettings'; // Use `ChatMessage` from `chatSettings`
import PreviewChatWindow, { PreviewChatProps } from '../../../components/common/ChatWindow/previewPage';

const saveChatSettings = async (companyDomain: string, settings: FloatingChatWindowProps) => {
  try {
    const response = await chatSettingsAPI.updateChatSettings(companyDomain, settings);
    return response;
  } catch (error) {
    console.error('Error saving chat settings:', error);
    throw error;
  }
};

interface ChatSettingsTabProps {
    companyDomain: string;
    }

const ChatSettingsTab: FC<ChatSettingsTabProps> = ({ companyDomain }) => {
  // State Management
  const [chatSettings, setChatSettings] = useState<FloatingChatWindowProps>({
    companyContext: companyDomain,
    primaryColor: '#1890ff',
    secondaryColor: '#ffffff',
    windowBackground: '#f5f5f5',
    userBubble: '#1890ff',
    assistantBubble: '#ffffff',
    userTextColor: '#ffffff',
    assistantTextColor: '#333333',
    fontFamily: 'Arial, sans-serif',
    avatar: {
    user: 'https://live.staticflickr.com/1541/25418897920_1c044646a1_b.jpg',
    assistant: 'https://i.pinimg.com/736x/92/7d/4b/927d4b85e3c66364c0c6f248cc6cbce7--free-pictures-reference-images.jpg',
    },
    helpButtonBackground: '#007bff',
    helpButtonTextColor: '#ffffff',
    helpButtonFont: 'Arial, sans-serif',
    presetButtonBackground: '#f0f7ff',
    presetButtonTextColor: '#007bff',
    presetButtonHoverBackground: '#e0efff',
    nameColor: '#555555',
    headerTitle: 'Chat Assistant',
    minimizedTitle: 'Chat',
    helpButtonText: 'Request Help',
    presetQuestions: ['How to book a ticket?', 'How to change my ticket?', 'How to refund my ticket?'],
    presetQuestionAbbreviations: ['Book', 'Change', 'Refund'], // Default abbreviations
    inputPlaceholder: 'Type a message...',
    sendButtonText: 'Send',
    stopButtonText: 'Stop',
    WaitingText: 'Waiting...',
    userName: 'User',
    assistantName: 'Assistant',
    companyName: 'Preview Company',
    initialMessages: [
      {
        id: '1',
        role: 'assistant',
        content: 'Welcome to the chat preview! Adjust the settings to see changes.',
        timestamp: Date.now(),
        status: 'delivered',
      },
    ],
    hidePresetOnSend: false,
  });

  const [loading, setLoading] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0); // State to trigger re-render of FloatingChatWindow
  const [mergedConfig, setMergedConfig] = useState<FloatingChatWindowProps | null>(null);

  // Fetch Settings
  useEffect(() => {
    const fetchSettings = async () => {
      try {
        setLoading(true);
        const settings = await chatSettingsAPI.getChatSettings(chatSettings.companyContext); // Await the result

        if (!settings || Object.keys(settings).length === 0) {
          console.log('No settings returned from API. Using default chatSettings.');
          setChatSettings(chatSettings); // Use default chatSettings
        } else {
          console.log('Fetched settings from API:', settings);
          const updatedSettings = {
            ...chatSettings, // Start with default chatSettings
            ...settings, // Override with fetched settings
            avatar: {
              user: settings.avatar?.user || chatSettings.avatar?.user || '', // Fallback to default or empty string
              assistant: settings.avatar?.assistant || chatSettings.avatar?.assistant || '', // Fallback to default or empty string
            },
          };
          setChatSettings(updatedSettings);
        }

        console.log('Settings have been processed. Proceeding with the next steps...');
        // Add any additional logic here that depends on the fetched settings
      } catch (error) {
        console.error('Failed to fetch chat settings:', error);
        setChatSettings(chatSettings); // Fallback to default chatSettings on error
      } finally {
        setLoading(false);
      }
    };

    fetchSettings();
    setRefreshKey((prev) => prev + 1); // Increment refreshKey to force re-render

  }, [chatSettings.companyContext]);

  useEffect(() => {
    if (mergedConfig) {
      console.log('Merged config in preview mode:', mergedConfig);
    }
  }, [mergedConfig]);

  // Handlers
  const handleSettingsChange = (key: keyof FloatingChatWindowProps, value: any) => {
    setChatSettings((prev) => ({
      ...prev,
      [key]: value,
    }));
  };

  const handleStyleChange = (key: keyof FloatingChatWindowProps, value: string) => {
    setChatSettings((prev) => ({
      ...prev,
      [key]: value,
    }));
  };

  const handleAvatarChange = (key: 'user' | 'assistant', value: string) => {
    setChatSettings((prev) => ({
      ...prev,
      avatar: {
        ...prev.avatar, // Ensure existing avatar properties are preserved
        [key]: value, // Update the specific key
      },
    }));
  };

  const handleSave = async () => {
    try {
      setLoading(true);
      console.log('Saving chat settings:', chatSettings); // Log the settings being saved
      await saveChatSettings(chatSettings.companyContext, chatSettings);
      alert('Settings saved successfully!');
    } catch (error) {
      console.error('Failed to save chat settings:', error);
      alert('Failed to save settings.');
    } finally {
      setLoading(false);
    }
  };

  const handleTest = () => {
    setRefreshKey((prev) => prev + 1); // Increment refreshKey to force re-render
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 4, color: '#333' }}>
      {/* Style Config Section */}
      <Box>

        <Typography variant="subtitle1" gutterBottom sx={{ color: '#333' }}>
          Style Configuration - Colors
        </Typography>
        <Box
          sx={{
            display: 'flex',
            flexDirection: 'row', // Arrange items in multiple columns
            flexWrap: 'wrap', // Allow wrapping to fit items
            gap: 2, // Maintain spacing between items
            '& > *': {
              minWidth: '200px !important', // Force minWidth to apply
              flex: '1 0 auto', // Allow items to grow and shrink
            },
          }}
        >
          <TextField
            label="Primary Color"
            type="color"
            value={chatSettings.primaryColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('primaryColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }} // Updated label color
          />
          <TextField
            label="Secondary Color"
            type="color"
            value={chatSettings.secondaryColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('secondaryColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Window Background"
            type="color"
            value={chatSettings.windowBackground || '#ffffff'} // Ensure default value
            onChange={(e) => handleStyleChange('windowBackground', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="User Bubble Color"
            type="color"
            value={chatSettings.userBubble || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('userBubble', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Assistant Bubble Color"
            type="color"
            value={chatSettings.assistantBubble || '#ffffff'} // Ensure default value
            onChange={(e) => handleStyleChange('assistantBubble', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="User Text Color"
            type="color"
            value={chatSettings.userTextColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('userTextColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Assistant Text Color"
            type="color"
            value={chatSettings.assistantTextColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('assistantTextColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Help Button Background"
            type="color"
            value={chatSettings.helpButtonBackground || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('helpButtonBackground', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Help Button Text Color"
            type="color"
            value={chatSettings.helpButtonTextColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('helpButtonTextColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Preset Button Background"
            type="color"
            value={chatSettings.presetButtonBackground || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('presetButtonBackground', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Preset Button Text Color"
            type="color"
            value={chatSettings.presetButtonTextColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('presetButtonTextColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Preset Button Hover Background"
            type="color"
            value={chatSettings.presetButtonHoverBackground || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('presetButtonHoverBackground', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Name Color"
            type="color"
            value={chatSettings.nameColor || '#000000'} // Ensure default value
            onChange={(e) => handleStyleChange('nameColor', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
        </Box>

        <Typography variant="subtitle1" gutterBottom sx={{ mt: 4, color: '#333' }}>
          Style Configuration - Text
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <TextField
            label="Font Family"
            value={chatSettings.fontFamily || ''} // Ensure default value
            onChange={(e) => handleStyleChange('fontFamily', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="User Avatar URL"
            value={chatSettings.avatar?.user || ''} // Ensure default value
            onChange={(e) => handleAvatarChange('user', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Assistant Avatar URL"
            value={chatSettings.avatar?.assistant || ''} // Ensure default value
            onChange={(e) => handleAvatarChange('assistant', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
        </Box>
      </Box>

      {/* General Config Section */}
      <Box>
        <Typography variant="subtitle1" gutterBottom sx={{ color: '#333' }}>
          General Configuration
        </Typography>
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          <TextField
            label="Header Title"
            value={chatSettings.headerTitle || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('headerTitle', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Minimized Title"
            value={chatSettings.minimizedTitle || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('minimizedTitle', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Help Button Text"
            value={chatSettings.helpButtonText || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('helpButtonText', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Input Placeholder"
            value={chatSettings.inputPlaceholder || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('inputPlaceholder', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Send Button Text"
            value={chatSettings.sendButtonText || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('sendButtonText', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Stop Button Text"
            value={chatSettings.stopButtonText || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('stopButtonText', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Waiting Text"
            value={chatSettings.WaitingText || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('WaitingText', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="User Name"
            value={chatSettings.userName || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('userName', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Assistant Name"
            value={chatSettings.assistantName || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('assistantName', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Company Name"
            value={chatSettings.companyName || ''} // Ensure default value
            onChange={(e) => handleSettingsChange('companyName', e.target.value)}
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Preset Question Abbreviations (Comma Separated)"
            value={chatSettings.presetQuestionAbbreviations?.join(', ') || ''} // Ensure default value
            onChange={(e) =>
              handleSettingsChange(
                'presetQuestionAbbreviations',
                e.target.value.split(',').map((q) => q.trim())
              )
            }
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Preset Questions (Comma Separated)"
            value={chatSettings.presetQuestions?.join(', ') || ''} // Ensure default value
            onChange={(e) =>
              handleSettingsChange('presetQuestions', e.target.value.split(',').map((q) => q.trim()))
            }
            InputLabelProps={{ style: { color: '#333' } }}
          />
          <TextField
            label="Initial Messages (JSON)"
            multiline
            minRows={4}
            value={JSON.stringify(chatSettings.initialMessages || [], null, 2)} // Ensure default value
            onChange={(e) => {
              try {
                const parsedMessages = JSON.parse(e.target.value); // Parse JSON input
                handleSettingsChange('initialMessages', parsedMessages);
              } catch (error) {
                console.error('Invalid JSON format:', error);
              }
            }}
            InputLabelProps={{ style: { color: '#333' } }}
          />
        </Box>
      </Box>

      {/* Save and Test Buttons */}
      <Box sx={{ display: 'flex', gap: 2 }}>
        <Button variant="contained" color="primary" onClick={handleSave} disabled={loading}>
          Save Settings
        </Button>
        <Button variant="outlined" color="secondary" onClick={handleTest}>
          Test Initial Messages
        </Button>
      </Box>

      {/* Chat Window Preview */}
      <Box>
        <PreviewChatWindow
          key={refreshKey} 
          {...chatSettings} 
          companyName={chatSettings.companyName}
          isPreview={true}
        />
      </Box>
    </Box>
  );
};

export default ChatSettingsTab;
