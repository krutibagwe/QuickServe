'use client';

import React, { useState, useEffect } from 'react';

interface MenuItem {
  id: number;
  name: string;
  price: number;
  description: string;  
  category: string;
  popular?: boolean;
  spicy?: boolean;
  premium?: boolean;
  sizes?: string[];
  includes?: string[];
}

interface OrderItem {
  id: number;
  name: string;
  price: number;
  quantity: number;
}

interface MenuDisplayProps {
  orderItems: OrderItem[];
  conversationState: string | null;
  aiResponse: string | null;
  onItemClick?: (item: MenuItem) => void;
}

export function DynamicMenuDisplay({ 
  orderItems, 
  conversationState, 
  aiResponse,
  onItemClick 
}: MenuDisplayProps) {
  const [menuData, setMenuData] = useState<Record<string, MenuItem[]>>({});
  const [relevantItems, setRelevantItems] = useState<MenuItem[]>([]);
  const [currentOffers, setCurrentOffers] = useState<any[]>([]);
  const [suggestedAddons, setSuggestedAddons] = useState<MenuItem[]>([]);

  // Fetch menu data on mount
  useEffect(() => {
    const fetchMenuData = async () => {
      try {
        const response = await fetch('http://localhost:8000/api/menu');
        const data = await response.json();
        if (data.success) {
          setMenuData(data.menu);
        }
      } catch (error) {
        console.error('Failed to fetch menu:', error);
      }
    };

    fetchMenuData();
  }, []);

  // Update relevant items based on conversation and order
  useEffect(() => {
    if (!menuData || Object.keys(menuData).length === 0) return;

    let relevant: MenuItem[] = [];
    let addons: MenuItem[] = [];
    
    // Get all menu items as flat array
    const allItems = Object.values(menuData).flat();

    if (orderItems.length === 0) {
      // Show popular items and combos when no order yet
      relevant = allItems.filter(item => item.popular || item.category === 'combos').slice(0, 6);
    } else {
      // Show relevant add-ons based on current order
      const orderCategories = orderItems.map(item => {
        const menuItem = allItems.find(m => m.id === item.id);
        return menuItem?.category;
      });

      // Suggest complementary items
      if (orderCategories.includes('chicken') || orderCategories.includes('burgers')) {
        addons = allItems.filter(item => 
          item.category === 'sides' || item.category === 'beverages'
        ).slice(0, 4);
      }

      if (orderCategories.includes('tacos')) {
        addons = allItems.filter(item => 
          item.category === 'sides' || item.category === 'beverages' || item.category === 'desserts'
        ).slice(0, 4);
      }

      // Show remaining popular items
      relevant = allItems.filter(item => 
        item.popular && !orderCategories.includes(item.category)
      ).slice(0, 4);
    }

    setRelevantItems(relevant);
    setSuggestedAddons(addons);

    // Update offers based on conversation state
    if (conversationState === 'upselling') {
      setCurrentOffers([
        {
          title: "🔥 Special Offer",
          description: "Add fries and drink for just $3 more!",
          savings: "$2.00 savings"
        }
      ]);
    } else if (orderItems.length > 0) {
      setCurrentOffers([
        {
          title: "💝 Combo Deal",
          description: "Make it a combo and save!",
          savings: "Save up to $2.50"
        }
      ]);
    }
  }, [menuData, orderItems, conversationState]);

  const formatPrice = (price: number) => `$${price.toFixed(2)}`;

  const getTotalPrice = () => {
    return orderItems.reduce((total, item) => total + (item.price * item.quantity), 0);
  };

  return (
    <div className="h-full flex flex-col space-y-4 p-4 bg-gray-50">
      {/* Current Order Summary */}
      {orderItems.length > 0 && (
        <div className="bg-green-50 border border-green-200 rounded-lg shadow-sm">
          <div className="p-4 pb-3 border-b border-green-100">
            <h3 className="text-lg font-semibold text-green-800">Your Order</h3>
          </div>
          <div className="p-4 space-y-2">
            {orderItems.map((item, index) => (
              <div key={index} className="flex justify-between items-center text-sm">
                <span className="font-medium">{item.quantity}x {item.name}</span>
                <span className="text-green-700 font-semibold">
                  {formatPrice(item.price * item.quantity)}
                </span>
              </div>
            ))}
            <hr className="my-2 border-green-200" />
            <div className="flex justify-between items-center font-bold text-green-800">
              <span>Total:</span>
              <span className="text-lg">{formatPrice(getTotalPrice())}</span>
            </div>
          </div>
        </div>
      )}

      {/* Current Offers */}
      {currentOffers.length > 0 && (
        <div className="bg-orange-50 border border-orange-200 rounded-lg shadow-sm">
          <div className="p-4 pb-3 border-b border-orange-100">
            <h3 className="text-lg font-semibold text-orange-800">🎉 Special Offers</h3>
          </div>
          <div className="p-4 space-y-2">
            {currentOffers.map((offer, index) => (
              <div key={index} className="p-2 bg-orange-100 rounded-lg">
                <div className="font-semibold text-orange-900">{offer.title}</div>
                <div className="text-sm text-orange-700">{offer.description}</div>
                {offer.savings && (
                  <span className="inline-block mt-1 px-2 py-1 text-xs font-medium bg-orange-200 text-orange-800 rounded">
                    {offer.savings}
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Suggested Add-ons */}
      {suggestedAddons.length > 0 && (
        <div className="bg-blue-50 border border-blue-200 rounded-lg shadow-sm">
          <div className="p-4 pb-3 border-b border-blue-100">
            <h3 className="text-lg font-semibold text-blue-800">
              🍟 Perfect with your order
            </h3>
          </div>
          <div className="p-4 space-y-2">
            <div className="grid grid-cols-1 gap-2">
              {suggestedAddons.map((item) => (
                <button
                  key={item.id}
                  className="w-full h-auto p-3 text-left bg-white border border-blue-200 rounded-lg hover:bg-blue-100 transition-colors flex justify-between items-start"
                  onClick={() => onItemClick?.(item)}
                >
                  <div className="flex-1">
                    <div className="font-medium text-blue-900">{item.name}</div>
                    <div className="text-xs text-blue-700 mt-1">{item.description}</div>
                  </div>
                  <div className="font-bold text-blue-800 ml-2">
                    {formatPrice(item.price)}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Popular Items */}
      {relevantItems.length > 0 && (
        <div className="flex-1 bg-white border border-gray-200 rounded-lg shadow-sm">
          <div className="p-4 pb-3 border-b border-gray-100">
            <h3 className="text-lg font-semibold">
              {orderItems.length === 0 ? '🌟 Popular Items' : '✨ You might also like'}
            </h3>
          </div>
          <div className="p-4 space-y-2">
            <div className="grid grid-cols-1 gap-2">
              {relevantItems.map((item) => (
                <button
                  key={item.id}
                  className="w-full h-auto p-3 text-left bg-white border border-gray-200 rounded-lg hover:bg-gray-100 transition-colors flex justify-between items-start"
                  onClick={() => onItemClick?.(item)}
                >
                  <div className="flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium">{item.name}</span>
                      {item.popular && (
                        <span className="inline-block px-2 py-1 text-xs font-medium bg-yellow-100 text-yellow-800 rounded">
                          Popular
                        </span>
                      )}
                      {item.spicy && (
                        <span className="inline-block px-2 py-1 text-xs font-medium bg-red-100 text-red-800 rounded">
                          🌶️ Spicy
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-gray-600 mt-1">{item.description}</div>
                    {item.includes && (
                      <div className="text-xs text-green-600 mt-1">
                        Includes: {item.includes.join(', ')}
                      </div>
                    )}
                  </div>
                  <div className="font-bold ml-2">
                    {formatPrice(item.price)}
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* AI Response Display */}
      {aiResponse && (
        <div className="bg-purple-50 border border-purple-200 rounded-lg shadow-sm">
          <div className="p-4 pb-2 border-b border-purple-100">
            <h3 className="text-sm font-semibold text-purple-800">🤖 QuickServe Assistant</h3>
          </div>
          <div className="p-4">
            <p className="text-sm text-purple-700">{aiResponse}</p>
          </div>
        </div>
      )}
    </div>
  );
}