import React, { useState, useRef, useEffect } from 'react';
import { ArrowUp, Loader2, X } from 'lucide-react';

interface PromptInputProps {
  onSend: (text: string) => void;
  disabled?: boolean;
}

export const PromptInput: React.FC<PromptInputProps> = ({ onSend, disabled }) => {
  const [text, setText] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // 自动调整输入框高度
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(
        textareaRef.current.scrollHeight,
        200
      )}px`;
    }
  }, [text]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSubmit = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  return (
    <div className="w-full pb-4 px-4 sm:px-6 relative z-20 pointer-events-auto transition-colors duration-200">
      <div className="max-w-4xl mx-auto flex flex-col gap-2">
        {/* DSH-style Rounded Rectangle Input Card (大圆角长方形输入卡片) */}
        <div className="group/input relative flex flex-col bg-white border border-slate-200/90 rounded-2xl sm:rounded-3xl shadow-md shadow-slate-200/40 focus-within:border-indigo-500/80 focus-within:ring-2 focus-within:ring-indigo-500/15 transition-all overflow-hidden">
          {/* Text Area Input */}
          <div className="px-4 pt-3.5 pb-1 relative">
            <textarea
              ref={textareaRef}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="输入指令"
              disabled={disabled}
              rows={1}
              className="w-full bg-transparent resize-none outline-none text-xs sm:text-sm text-slate-800 placeholder-slate-400 max-h-[200px] disabled:opacity-60 leading-relaxed font-sans"
            />
          </div>

          {/* Bottom Toolbar inside the Rounded Card */}
          <div className="flex items-center justify-between px-3.5 pb-2.5 pt-1 select-none">
            {/* Left Status & Clear */}
            <div className="flex items-center gap-2">
              {text && !disabled && (
                <button
                  onClick={() => setText('')}
                  title="清空当前输入"
                  className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-600 transition-colors px-1.5 py-0.5 rounded hover:bg-slate-100"
                >
                  <X className="w-3 h-3" />
                  <span>清空</span>
                </button>
              )}
            </div>

            {/* Right Quick Info & Send Action */}
            <div className="flex items-center gap-2.5">
              <span className="text-[11px] font-mono text-slate-400 hidden sm:inline">
                Enter 发送
              </span>

              <button
                onClick={handleSubmit}
                disabled={disabled || !text.trim()}
                className="w-8 h-8 rounded-full flex items-center justify-center bg-indigo-600 hover:bg-indigo-500 active:scale-95 text-white transition-all shadow-xs shadow-indigo-600/30 disabled:opacity-30 disabled:pointer-events-none disabled:bg-slate-300 shrink-0"
                title="发送指令"
              >
                {disabled ? (
                  <Loader2 className="w-4 h-4 animate-spin text-white" />
                ) : (
                  <ArrowUp className="w-4 h-4 stroke-[2.5]" />
                )}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
