import React from 'react'

const AboutUsSection = () => {
  return (
    <section id='about' className='py-40 px-4'>
      <div>
        <h2 className="mb-12 text-center font-michroma text-3xl font-bold tracking-tight text-white md:text-5xl">
          About Us
        </h2>
        <p className="max-w-3xl mx-auto text-center text-lg text-neutral-600 dark:text-neutral-400 font-sans mb-16">
          At QuickServe, we are dedicated to transforming the way businesses handle customer orders. Our mission is to streamline order processing through cutting-edge AI technology, ensuring accuracy, efficiency, and exceptional service. We believe in empowering businesses to focus on what they do best while we take care of the rest.
        </p>
        
        <div className="grid grid-cols-1 md:grid-cols-2 gap-8 max-w-4xl mx-auto">
          <div className="relative group">
            <div className="absolute inset-0 bg-gradient-to-r from-blue-600 to-purple-600 rounded-lg blur opacity-25 group-hover:opacity-40 transition duration-1000 group-hover:duration-200"></div>
            <div className="relative bg-neutral-900 border border-neutral-800 rounded-lg p-8 h-full">
              <div className="flex items-center mb-4">
                <div className="w-12 h-12 bg-blue-500/20 rounded-lg flex items-center justify-center mr-4">
                  <svg className="w-6 h-6 text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z" />
                  </svg>
                </div>
                <h3 className="text-xl font-bold text-white">Our Vision</h3>
              </div>
              <p className="text-neutral-400 leading-relaxed">
                To be the leading AI-powered order management platform that revolutionizes customer service across all industries, making seamless order processing accessible to businesses of every size.
              </p>
            </div>
          </div>

          <div className="relative group">
            <div className="absolute inset-0 bg-gradient-to-r from-purple-600 to-pink-600 rounded-lg blur opacity-25 group-hover:opacity-40 transition duration-1000 group-hover:duration-200"></div>
            <div className="relative bg-neutral-900 border border-neutral-800 rounded-lg p-8 h-full">
              <div className="flex items-center mb-4">
                <div className="w-12 h-12 bg-purple-500/20 rounded-lg flex items-center justify-center mr-4">
                  <svg className="w-6 h-6 text-purple-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </div>
                <h3 className="text-xl font-bold text-white">Our Mission</h3>
              </div>
              <p className="text-neutral-400 leading-relaxed">
                To empower businesses with intelligent automation that eliminates order processing errors, reduces operational costs, and enhances customer satisfaction through innovative AI technology.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

export default AboutUsSection
