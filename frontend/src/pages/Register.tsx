import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { Crosshair } from 'lucide-react';
import { register as registerUser, getMe, toAuthTokens } from '@/api/auth';
import { useAuth } from '@/hooks/useAuth';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { toast } from '@/store/notifications';

const schema = z.object({
  email: z.string().email('Invalid email'),
  username: z.string().min(3, 'Username must be at least 3 characters'),
  fullName: z.string().optional(),
  password: z.string().min(8, 'Password must be at least 8 characters'),
  confirmPassword: z.string(),
}).refine((d) => d.password === d.confirmPassword, {
  message: 'Passwords do not match',
  path: ['confirmPassword'],
});

type FormData = z.infer<typeof schema>;

export default function Register() {
  const navigate = useNavigate();
  const { login: storeLogin } = useAuth();

  const { register, handleSubmit, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
  });

  const mutation = useMutation({
    mutationFn: async (data: FormData) => {
      const tokens = await registerUser({
        email: data.email,
        username: data.username,
        password: data.password,
        fullName: data.fullName,
      });
      const user = await getMe();
      return { tokens, user };
    },
    onSuccess: ({ tokens, user }) => {
      storeLogin(toAuthTokens(tokens), user);
      toast.success('Account created! Welcome aboard.');
      navigate('/dashboard');
    },
    onError: () => {
      toast.error('Registration failed. Email may already be in use.');
    },
  });

  return (
    <div className="min-h-screen bg-[#0f1117] flex items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="flex items-center justify-center gap-2.5 mb-8">
          <div className="flex items-center justify-center h-10 w-10 rounded-xl bg-indigo-600">
            <Crosshair className="h-5 w-5 text-white" />
          </div>
          <span className="font-bold text-white text-xl tracking-tight">MarketSniper</span>
        </div>

        <div className="rounded-xl border border-zinc-800 bg-[#1a1d2e] p-6">
          <h1 className="text-lg font-semibold text-white mb-1">Create account</h1>
          <p className="text-sm text-zinc-400 mb-6">Start hunting deals today</p>

          <form onSubmit={handleSubmit((data) => mutation.mutate(data))} className="space-y-4">
            <div>
              <label className="block text-xs text-zinc-400 mb-1.5">Email</label>
              <Input type="email" {...register('email')} placeholder="you@example.com" />
              {errors.email && <p className="text-xs text-red-400 mt-1">{errors.email.message}</p>}
            </div>

            <div>
              <label className="block text-xs text-zinc-400 mb-1.5">Username</label>
              <Input {...register('username')} placeholder="dealsniper99" />
              {errors.username && <p className="text-xs text-red-400 mt-1">{errors.username.message}</p>}
            </div>

            <div>
              <label className="block text-xs text-zinc-400 mb-1.5">Full Name <span className="text-zinc-600">(optional)</span></label>
              <Input {...register('fullName')} placeholder="John Doe" />
            </div>

            <div>
              <label className="block text-xs text-zinc-400 mb-1.5">Password</label>
              <Input type="password" {...register('password')} placeholder="••••••••" />
              {errors.password && <p className="text-xs text-red-400 mt-1">{errors.password.message}</p>}
            </div>

            <div>
              <label className="block text-xs text-zinc-400 mb-1.5">Confirm Password</label>
              <Input type="password" {...register('confirmPassword')} placeholder="••••••••" />
              {errors.confirmPassword && (
                <p className="text-xs text-red-400 mt-1">{errors.confirmPassword.message}</p>
              )}
            </div>

            <Button type="submit" className="w-full" disabled={mutation.isPending}>
              {mutation.isPending ? 'Creating account...' : 'Create account'}
            </Button>
          </form>

          <p className="text-center text-sm text-zinc-500 mt-4">
            Already have an account?{' '}
            <Link to="/login" className="text-indigo-400 hover:text-indigo-300">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
