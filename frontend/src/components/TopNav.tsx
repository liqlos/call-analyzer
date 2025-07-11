'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { MicrophoneIcon, MagnifyingGlassIcon, ArrowUpTrayIcon, Cog6ToothIcon } from '@heroicons/react/24/outline';

const navigation = [
  { name: 'Search', href: '/', icon: MagnifyingGlassIcon },
  { name: 'Upload', href: '/upload', icon: ArrowUpTrayIcon },
  { name: 'Speakers', href: '/speakers', icon: MicrophoneIcon },
  { name: 'Settings', href: '/settings', icon: Cog6ToothIcon }
];

export default function TopNav() {
  const pathname = usePathname();

  return (
    <nav className="bg-gradient-to-r from-blue-600 to-indigo-700 text-white shadow-lg">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex h-16 justify-between items-center">
          <div className="flex items-center">
            <Link href="/" className="flex flex-shrink-0 items-center group transition-all duration-300 ease-in-out">
              <div className="flex items-center justify-center w-10 h-10 rounded-full bg-white bg-opacity-20 backdrop-blur-sm mr-3 group-hover:bg-opacity-30 transition-all duration-300">
                <MicrophoneIcon className="h-6 w-6 text-white" />
              </div>
              <span className="text-xl font-bold tracking-tight text-white">Call Analyzer</span>
            </Link>
            <div className="hidden sm:ml-10 sm:flex sm:space-x-8">
              {navigation.map((item) => {
                const isActive = pathname === item.href;
                return (
                  <Link
                    key={item.name}
                    href={item.href}
                    className={`inline-flex items-center px-3 py-1 text-sm font-medium transition-all duration-300 rounded-full ${
                      isActive
                        ? 'bg-white text-indigo-700 shadow-md'
                        : 'text-white hover:bg-white hover:bg-opacity-20'
                    }`}
                  >
                    <item.icon className="mr-1.5 h-4 w-4" />
                    {item.name}
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Mobile menu */}
      <div className="sm:hidden bg-indigo-800 bg-opacity-90 backdrop-blur-sm">
        <div className="space-y-1 p-3">
          {navigation.map((item) => {
            const isActive = pathname === item.href;
            return (
              <Link
                key={item.name}
                href={item.href}
                className={`flex items-center rounded-lg px-4 py-2.5 text-base font-medium transition-all duration-300 ${
                  isActive
                    ? 'bg-white text-indigo-700'
                    : 'text-white hover:bg-white hover:bg-opacity-10'
                }`}
              >
                <item.icon className="mr-3 h-5 w-5" />
                {item.name}
              </Link>
            );
          })}
        </div>
      </div>
    </nav>
  );
}
