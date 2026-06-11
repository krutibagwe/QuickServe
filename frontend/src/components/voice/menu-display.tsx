"use client";

import { useState, useEffect } from "react";
import { motion } from "framer-motion";
import { Plus, Minus, Check, ArrowLeft } from "lucide-react";

interface MenuDisplayProps {
  transcription: string;
  onOrderConfirm: (order: any) => void;
  onGoBack: () => void;
}

export function MenuDisplay({ transcription, onOrderConfirm, onGoBack }: MenuDisplayProps) {
  const [menu, setMenu] = useState<any>(null);
  const [selectedItems, setSelectedItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchMenu();
  }, []);

  const fetchMenu = async () => {
    try {
      const response = await fetch('http://localhost:8000/api/menu');
      const data = await response.json();
      setMenu(data.menu);
    } catch (error) {
      console.error('Failed to fetch menu:', error);
    } finally {
      setLoading(false);
    }
  };

  const addToOrder = (item: any) => {
    setSelectedItems(prev => {
      const existingIndex = prev.findIndex(i => i.id === item.id);
      if (existingIndex >= 0) {
        const updated = [...prev];
        updated[existingIndex].quantity += 1;
        return updated;
      }
      return [...prev, { ...item, quantity: 1 }];
    });
  };

  const removeFromOrder = (itemId: number) => {
    setSelectedItems(prev => {
      const existingIndex = prev.findIndex(i => i.id === itemId);
      if (existingIndex >= 0) {
        const updated = [...prev];
        if (updated[existingIndex].quantity > 1) {
          updated[existingIndex].quantity -= 1;
        } else {
          updated.splice(existingIndex, 1);
        }
        return updated;
      }
      return prev;
    });
  };

  const getTotalPrice = () => {
    return selectedItems.reduce((total, item) => total + (item.price * item.quantity), 0);
  };

  const handleConfirmOrder = () => {
    const orderData = {
      items: selectedItems,
      total: getTotalPrice(),
      transcription,
      timestamp: new Date().toISOString(),
    };
    onOrderConfirm(orderData);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="w-8 h-8 border-2 border-violet-400 border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <div className="max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <button
          onClick={onGoBack}
          className="flex items-center gap-2 text-neutral-400 hover:text-white transition-colors"
        >
          <ArrowLeft className="w-5 h-5" />
          Back to Voice Order
        </button>
        
        <h2 className="text-2xl font-bold">Review & Add Items</h2>
        
        <div className="text-right">
          <p className="text-sm text-neutral-400">Total</p>
          <p className="text-xl font-bold text-violet-400">₹{getTotalPrice().toFixed(2)}</p>
        </div>
      </div>

      {/* Transcription Display */}
      <div className="mb-8 p-4 rounded-xl border border-neutral-800 bg-neutral-900/50">
        <p className="text-sm text-neutral-400 mb-2">You said:</p>
        <p className="text-white italic">"{transcription}"</p>
      </div>

      <div className="grid lg:grid-cols-3 gap-8">
        {/* Menu Items */}
        <div className="lg:col-span-2">
          {Object.entries(menu || {}).map(([category, items]) => (
            <div key={category} className="mb-8">
              <h3 className="text-xl font-semibold mb-4 capitalize text-violet-400">
                {category}
              </h3>
              <div className="grid gap-4">
                {(items as any[]).map((item) => {
                  const selectedItem = selectedItems.find(i => i.id === item.id);
                  const quantity = selectedItem?.quantity || 0;

                  return (
                    <motion.div
                      key={item.id}
                      className="flex items-center justify-between p-4 rounded-xl border border-neutral-800 bg-neutral-900/30 hover:bg-neutral-900/50 transition-colors"
                      whileHover={{ scale: 1.01 }}
                    >
                      <div className="flex-1">
                        <h4 className="font-medium text-white">{item.name}</h4>
                        <p className="text-sm text-neutral-400 mb-2">{item.description}</p>
                        <p className="text-violet-400 font-semibold">₹{item.price}</p>
                      </div>
                      
                      <div className="flex items-center gap-3">
                        {quantity > 0 && (
                          <button
                            onClick={() => removeFromOrder(item.id)}
                            className="w-8 h-8 rounded-full bg-neutral-700 hover:bg-neutral-600 flex items-center justify-center transition-colors"
                          >
                            <Minus className="w-4 h-4" />
                          </button>
                        )}
                        
                        {quantity > 0 && (
                          <span className="w-8 text-center font-medium">{quantity}</span>
                        )}
                        
                        <button
                          onClick={() => addToOrder(item)}
                          className="w-8 h-8 rounded-full bg-violet-600 hover:bg-violet-700 flex items-center justify-center transition-colors"
                        >
                          <Plus className="w-4 h-4" />
                        </button>
                      </div>
                    </motion.div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>

        {/* Order Summary */}
        <div className="lg:col-span-1">
          <div className="sticky top-24 p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-semibold mb-4">Order Summary</h3>
            
            {selectedItems.length === 0 ? (
              <p className="text-neutral-400 text-sm">No items selected</p>
            ) : (
              <>
                <div className="space-y-3 mb-6">
                  {selectedItems.map((item) => (
                    <div key={item.id} className="flex justify-between text-sm">
                      <span className="text-neutral-300">
                        {item.name} x{item.quantity}
                      </span>
                      <span className="text-white">₹{(item.price * item.quantity).toFixed(2)}</span>
                    </div>
                  ))}
                </div>
                
                <div className="border-t border-neutral-700 pt-4 mb-6">
                  <div className="flex justify-between font-semibold">
                    <span>Total</span>
                    <span className="text-violet-400">₹{getTotalPrice().toFixed(2)}</span>
                  </div>
                </div>
                
                <motion.button
                  onClick={handleConfirmOrder}
                  className="w-full flex items-center justify-center gap-2 py-3 rounded-lg bg-violet-600 hover:bg-violet-700 text-white font-medium transition-colors"
                  whileHover={{ scale: 1.02 }}
                  whileTap={{ scale: 0.98 }}
                >
                  <Check className="w-5 h-5" />
                  Confirm Order
                </motion.button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}