"use client";

import { useState, useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Mic, MicOff, RotateCcw } from "lucide-react";
import { cn } from "../../lib/utils";
import { useVoiceRecorder } from "../../hooks/use-voice-recorder";

interface VoiceRecorderProps {
  onTranscriptionComplete?: (result: any) => void;
  onRecordingStateChange?: (isRecording: boolean) => void;
  className?: string;
}

export function VoiceRecorder({ 
  onTranscriptionComplete, 
  onRecordingStateChange,
  className 
}: VoiceRecorderProps) {
  const {
    isRecording,
    isProcessing,
    transcription,
    confidence,
    error,
    startRecording,
    stopRecording,
    resetRecording,
  } = useVoiceRecorder({
    useWebSocket: false,
    apiEndpoint: 'http://localhost:8000/api/process-voice-order'
  });

  const [audioLevel, setAudioLevel] = useState(0);
  const visualizerBars = 48;

  // Simulate audio level for visualization
  useEffect(() => {
    if (isRecording) {
      const interval = setInterval(() => {
        setAudioLevel(Math.random() * 100);
      }, 100);
      return () => clearInterval(interval);
    } else {
      setAudioLevel(0);
    }
  }, [isRecording]);

  const handleStartRecording = async () => {
    try {
      await startRecording();
      onRecordingStateChange?.(true);
    } catch (error) {
      console.error('Failed to start recording:', error);
    }
  };

  const handleStopRecording = () => {
    stopRecording();
    onRecordingStateChange?.(false);
  };

  const handleReset = () => {
    resetRecording();
  };

  return (
    <div className={cn("w-full max-w-2xl mx-auto py-8", className)}>
      <div className="relative flex flex-col items-center space-y-6">
        
        {/* Main Recording Button */}
        <div className="relative">
          <motion.button
            onClick={isRecording ? handleStopRecording : handleStartRecording}
            disabled={isProcessing}
            className={cn(
              "relative w-24 h-24 rounded-full flex items-center justify-center transition-all duration-300",
              "border-2 border-neutral-600 bg-neutral-900/80 backdrop-blur-sm",
              "hover:border-violet-400 hover:shadow-[0_0_30px_rgba(139,92,246,0.3)]",
              isRecording && "border-red-400 bg-red-500/20 shadow-[0_0_40px_rgba(239,68,68,0.4)]",
              isProcessing && "border-violet-400 bg-violet-500/20 animate-pulse"
            )}
            whileHover={{ scale: 1.05 }}
            whileTap={{ scale: 0.95 }}
          >
            {isProcessing ? (
              <motion.div
                className="w-8 h-8 border-2 border-violet-400 border-t-transparent rounded-full"
                animate={{ rotate: 360 }}
                transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
              />
            ) : isRecording ? (
              <MicOff className="w-8 h-8 text-red-400" />
            ) : (
              <Mic className="w-8 h-8 text-neutral-400" />
            )}
            
            {/* Ripple Effect for Recording */}
            <AnimatePresence>
              {isRecording && (
                <motion.div
                  className="absolute inset-0 rounded-full border-2 border-red-400"
                  initial={{ scale: 1, opacity: 1 }}
                  animate={{ scale: 2, opacity: 0 }}
                  exit={{ scale: 1, opacity: 0 }}
                  transition={{ duration: 1.5, repeat: Infinity }}
                />
              )}
            </AnimatePresence>
          </motion.button>
        </div>

        {/* Status Text */}
        <div className="text-center">
          <motion.p 
            className="text-sm font-medium text-neutral-300"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
          >
            {isProcessing 
              ? "Processing your order..." 
              : isRecording 
                ? "Listening... Speak your order"
                : "Tap to start voice order"}
          </motion.p>
          
          {confidence && (
            <p className="text-xs text-neutral-500 mt-1">
              Confidence: {Math.round(confidence * 100)}%
            </p>
          )}
        </div>

        {/* Audio Visualizer */}
        <div className="flex items-center justify-center gap-1 h-16 w-full max-w-md">
          {[...Array(visualizerBars)].map((_, i) => (
            <motion.div
              key={i}
              className={cn(
                "w-1 rounded-full transition-all duration-150",
                isRecording 
                  ? "bg-gradient-to-t from-red-500 to-red-300" 
                  : "bg-neutral-600"
              )}
              style={{
                height: isRecording 
                  ? `${Math.max(4, audioLevel * 0.6 + Math.random() * 20)}px`
                  : "4px"
              }}
              animate={isRecording ? {
                height: [`${Math.max(4, audioLevel * 0.6)}px`, `${Math.max(4, audioLevel * 0.6 + Math.random() * 30)}px`]
              } : {}}
              transition={{ duration: 0.1, delay: i * 0.01 }}
            />
          ))}
        </div>

        {/* Transcription Display */}
        <AnimatePresence>
          {transcription && (
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              className="w-full max-w-lg p-6 rounded-2xl border border-neutral-800 bg-neutral-900/50 backdrop-blur-sm"
            >
              <h3 className="text-sm font-medium text-neutral-400 mb-2">Your Order:</h3>
              <p className="text-white text-lg leading-relaxed">{transcription}</p>

              <div className="flex gap-3 mt-4">
                {/* Removed redundant "Confirm Order" here */}
                <motion.button
                  onClick={handleReset}
                  className="flex items-center gap-2 px-4 py-2 rounded-lg border border-neutral-600 text-neutral-300 hover:bg-neutral-800 transition-colors"
                  whileHover={{ scale: 1.02 }}
                  whileTap={{ scale: 0.98 }}
                >
                  <RotateCcw className="w-4 h-4" />
                  Try Again
                </motion.button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Error Display */}
        <AnimatePresence>
          {error && (
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              className="w-full max-w-lg p-4 rounded-lg border border-red-600 bg-red-500/10 backdrop-blur-sm"
            >
              <p className="text-red-400 text-sm">{error}</p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}