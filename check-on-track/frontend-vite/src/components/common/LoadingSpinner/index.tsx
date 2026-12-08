// src/components/LoadingSpinner.tsx
import { CSSProperties } from 'react';

interface LoadingSpinnerProps {
  size?: number;     // 默认 24px
  color?: string;    // 默认当前文字颜色
  className?: string;
  style?: CSSProperties;
}

/**
 * 通用加载指示器组件
 * 
 * 使用示例：
 * <LoadingSpinner size={32} color="#1890ff" />
 */
export default function LoadingSpinner({
  size = 24,
  color = 'currentColor',
  className = '',
  style
}: LoadingSpinnerProps) {
  // 方案一：环形旋转动画（推荐）
  return (
    <svg
      className={`loading-spinner ${className}`}
      width={size}
      height={size}
      viewBox="0 0 38 38"
      xmlns="http://www.w3.org/2000/svg"
      style={style}
      role="status"
      aria-label="Loading"
    >
      <g fill="none" fillRule="evenodd">
        <g transform="translate(1 1)" strokeWidth="2">
          <circle stroke={color} strokeOpacity=".3" cx="18" cy="18" r="18"/>
          <path d="M36 18c0-9.94-8.06-18-18-18">
            <animateTransform
              attributeName="transform"
              type="rotate"
              from="0 18 18"
              to="360 18 18"
              dur="1s"
              repeatCount="indefinite"
            />
          </path>
        </g>
      </g>
    </svg>
  );

  // 方案二：点状脉冲动画（备用）
  // return (
  //   <div 
  //     className={`dot-pulse ${className}`}
  //     style={{
  //       '--size': `${size}px`,
  //       '--color': color,
  //       ...style
  //     } as CSSProperties}
  //     role="status"
  //     aria-label="Loading"
  //   >
  //     <div className="dot"></div>
  //     <div className="dot"></div>
  //     <div className="dot"></div>
  //   </div>
  // );
}

// 如果使用方案二，需要添加以下 CSS：
/*
.dot-pulse {
  display: flex;
  gap: calc(var(--size) * 0.25);
  align-items: center;
  height: var(--size);
}

.dot-pulse .dot {
  width: calc(var(--size) * 0.5);
  height: calc(var(--size) * 0.5);
  border-radius: 50%;
  background: var(--color);
  animation: dot-pulse 1.4s infinite ease-in-out;
}

.dot-pulse .dot:nth-child(2) {
  animation-delay: 0.2s;
}

.dot-pulse .dot:nth-child(3) {
  animation-delay: 0.4s;
}

@keyframes dot-pulse {
  0%, 80%, 100% { transform: scale(0); }
  40% { transform: scale(1); }
}
*/