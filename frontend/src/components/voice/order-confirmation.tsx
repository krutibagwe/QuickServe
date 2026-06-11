"use client";

import { useState, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { 
  Check, 
  Clock, 
  CreditCard, 
  MapPin, 
  Phone, 
  User,
  Receipt,
  ArrowRight,
  Download,
  Share
} from "lucide-react";
import { cn } from "../../lib/utils";

interface OrderConfirmationProps {
  orderData: {
    items: Array<{
      id: number;
      name: string;
      price: number;
      quantity: number;
      description?: string;
    }>;
    total: number;
    transcription: string;
    timestamp: string;
  };
  onNewOrder: () => void;
}

export function OrderConfirmation({ orderData, onNewOrder }: OrderConfirmationProps) {
  const [orderStatus, setOrderStatus] = useState<'confirmed' | 'preparing' | 'ready' | 'completed'>('confirmed');
  const [estimatedTime, setEstimatedTime] = useState(15);
  const [orderId] = useState(() => `QS${Date.now().toString().slice(-6)}`);

  // Simulate order progress
  useEffect(() => {
    const timer = setTimeout(() => setOrderStatus('preparing'), 2000);
    const timer2 = setTimeout(() => setOrderStatus('ready'), 8000);
    const timer3 = setTimeout(() => setOrderStatus('completed'), 12000);

    const countdownTimer = setInterval(() => {
      setEstimatedTime(prev => Math.max(0, prev - 1));
    }, 60000); // Update every minute

    return () => {
      clearTimeout(timer);
      clearTimeout(timer2);
      clearTimeout(timer3);
      clearInterval(countdownTimer);
    };
  }, []);

  const getStatusInfo = () => {
    switch (orderStatus) {
      case 'confirmed':
        return {
          icon: Check,
          title: "Order Confirmed!",
          subtitle: "Your order has been received and is being processed",
          color: "text-green-400",
          bgColor: "bg-green-500/10",
          borderColor: "border-green-500/30"
        };
      case 'preparing':
        return {
          icon: Clock,
          title: "Preparing Your Order",
          subtitle: "Our chefs are working on your delicious meal",
          color: "text-orange-400",
          bgColor: "bg-orange-500/10",
          borderColor: "border-orange-500/30"
        };
      case 'ready':
        return {
          icon: Receipt,
          title: "Order Ready!",
          subtitle: "Your order is ready for pickup",
          color: "text-violet-400",
          bgColor: "bg-violet-500/10",
          borderColor: "border-violet-500/30"
        };
      case 'completed':
        return {
          icon: Check,
          title: "Order Completed",
          subtitle: "Thank you for choosing QuickServe!",
          color: "text-green-400",
          bgColor: "bg-green-500/10",
          borderColor: "border-green-500/30"
        };
    }
  };

  const statusInfo = getStatusInfo();
  const StatusIcon = statusInfo.icon;

  return (
    <div className="max-w-4xl mx-auto">
      
      {/* Status Header */}
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className={cn(
          "text-center p-8 rounded-2xl border mb-8",
          statusInfo.bgColor,
          statusInfo.borderColor
        )}
      >
        <motion.div
          initial={{ scale: 0 }}
          animate={{ scale: 1 }}
          transition={{ delay: 0.2, type: "spring", stiffness: 200 }}
          className={cn(
            "w-16 h-16 rounded-full flex items-center justify-center mx-auto mb-4",
            statusInfo.bgColor,
            "border-2",
            statusInfo.borderColor
          )}
        >
          <StatusIcon className={cn("w-8 h-8", statusInfo.color)} />
        </motion.div>
        
        <h1 className={cn("text-3xl font-bold mb-2", statusInfo.color)}>
          {statusInfo.title}
        </h1>
        <p className="text-neutral-400">{statusInfo.subtitle}</p>
        
        {orderStatus !== 'completed' && (
          <div className="mt-4">
            <p className="text-sm text-neutral-500">Estimated time remaining</p>
            <p className={cn("text-2xl font-bold", statusInfo.color)}>
              {estimatedTime} minutes
            </p>
          </div>
        )}
      </motion.div>

      <div className="grid lg:grid-cols-3 gap-8">
        
        {/* Order Details */}
        <div className="lg:col-span-2 space-y-6">
          
          {/* Order ID & Info */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-xl font-semibold">Order Details</h2>
              <span className="px-3 py-1 rounded-full bg-violet-500/20 text-violet-400 text-sm font-medium">
                #{orderId}
              </span>
            </div>
            
            <div className="grid md:grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-neutral-400">Order Time</p>
                <p className="text-white">{new Date(orderData.timestamp).toLocaleString()}</p>
              </div>
              <div>
                <p className="text-neutral-400">Payment Status</p>
                <p className="text-green-400 flex items-center gap-1">
                  <Check className="w-4 h-4" />
                  Paid
                </p>
              </div>
            </div>
          </div>

          {/* Original Voice Order */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-medium mb-3 flex items-center gap-2">
              <User className="w-5 h-5 text-violet-400" />
              Your Voice Order
            </h3>
            <div className="p-4 rounded-lg bg-neutral-800/50 border border-neutral-700">
              <p className="text-neutral-300 italic">"{orderData.transcription}"</p>
            </div>
          </div>

          {/* Order Items */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-medium mb-4">Order Items</h3>
            <div className="space-y-3">
              {orderData.items.map((item, index) => (
                <motion.div
                  key={item.id}
                  initial={{ opacity: 0, x: -20 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: index * 0.1 }}
                  className="flex items-center justify-between p-4 rounded-lg bg-neutral-800/30 border border-neutral-700"
                >
                  <div className="flex-1">
                    <h4 className="font-medium text-white">{item.name}</h4>
                    {item.description && (
                      <p className="text-sm text-neutral-400">{item.description}</p>
                    )}
                    <p className="text-sm text-violet-400">₹{item.price} each</p>
                  </div>
                  <div className="text-right">
                    <p className="text-neutral-400">Qty: {item.quantity}</p>
                    <p className="font-semibold text-white">₹{(item.price * item.quantity).toFixed(2)}</p>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </div>

        {/* Sidebar */}
        <div className="space-y-6">
          
          {/* Order Total */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-medium mb-4">Order Summary</h3>
            
            <div className="space-y-2 text-sm">
              <div className="flex justify-between">
                <span className="text-neutral-400">Subtotal</span>
                <span className="text-white">₹{orderData.total.toFixed(2)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-neutral-400">Tax (5%)</span>
                <span className="text-white">₹{(orderData.total * 0.05).toFixed(2)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-neutral-400">Service Fee</span>
                <span className="text-white">₹10.00</span>
              </div>
              <div className="border-t border-neutral-700 pt-2 mt-3">
                <div className="flex justify-between font-semibold text-lg">
                  <span>Total</span>
                  <span className="text-violet-400">₹{(orderData.total * 1.05 + 10).toFixed(2)}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Pickup Information */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-medium mb-4 flex items-center gap-2">
              <MapPin className="w-5 h-5 text-violet-400" />
              Pickup Information
            </h3>
            
            <div className="space-y-3 text-sm">
              <div>
                <p className="text-neutral-400">Restaurant</p>
                <p className="text-white">QuickServe Main Branch</p>
                <p className="text-neutral-300">123 Food Street, City Center</p>
              </div>
              
              <div>
                <p className="text-neutral-400">Contact</p>
                <p className="text-white flex items-center gap-2">
                  <Phone className="w-4 h-4" />
                  +91 98765 43210
                </p>
              </div>
            </div>
          </div>

          {/* Payment Method */}
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-medium mb-4 flex items-center gap-2">
              <CreditCard className="w-5 h-5 text-violet-400" />
              Payment Method
            </h3>
            
            <div className="flex items-center gap-3">
              <div className="w-12 h-8 rounded bg-gradient-to-r from-blue-500 to-purple-600 flex items-center justify-center">
                <span className="text-white text-xs font-bold">VISA</span>
              </div>
              <div>
                <p className="text-white">•••• •••• •••• 4242</p>
                <p className="text-sm text-green-400">Payment Successful</p>
              </div>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="space-y-3">
            {orderStatus === 'completed' && (
              <motion.button
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                onClick={onNewOrder}
                className="w-full flex items-center justify-center gap-2 py-3 rounded-lg bg-violet-600 hover:bg-violet-700 text-white font-medium transition-colors"
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
              >
                Place New Order
                <ArrowRight className="w-5 h-5" />
              </motion.button>
            )}
            
            <button className="w-full flex items-center justify-center gap-2 py-3 rounded-lg border border-neutral-600 text-neutral-300 hover:bg-neutral-800 transition-colors">
              <Download className="w-5 h-5" />
              Download Receipt
            </button>
            
            <button className="w-full flex items-center justify-center gap-2 py-3 rounded-lg border border-neutral-600 text-neutral-300 hover:bg-neutral-800 transition-colors">
              <Share className="w-5 h-5" />
              Share Order
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}