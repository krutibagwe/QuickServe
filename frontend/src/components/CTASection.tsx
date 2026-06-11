import React from 'react'
import { Ripple } from './ui/ripple'

const CTASection = () => {
  return (
    <div className='relative mx-auto h-90 flex max-w-5xl rounded-3xl overflow-hidden bg-white/4'>
      <div className="relative z-10 flex flex-col items-start justify-center h-full w-1/2 pl-8 md:pl-12 font-sans">
        <h2 className="text-3xl md:text-4xl font-bold text-white mb-4">
          Let's Get In Touch.
        </h2>
        <p className="text-white/90 mb-6 max-w-md">
          Your laboratory instruments should serve you, not the other way around. We're happy to help you.
        </p>
        <div className="flex gap-4">
          <button className="bg-black text-white px-6 py-3 rounded-full hover:bg-white hover:text-gray-900 transition-colors cursor-pointer">
            Order Now!
          </button>
        </div>
      </div>
      
      <div className="relative w-1/2 h-full flex items-center justify-center">
        <h2 className='font-sans text-2xl md:text-3xl font-bold text-white mb-4 z-20 relative'>QuickServe</h2>
        <Ripple 
          className='absolute inset-0 w-full h-full'
        />
      </div>
      
      <div className="absolute inset-0 bg-gradient-to-r from-black/20 via-transparent to-black/20 pointer-events-none mix-blend-overlay"></div>
    </div>
  )
}

export default CTASection