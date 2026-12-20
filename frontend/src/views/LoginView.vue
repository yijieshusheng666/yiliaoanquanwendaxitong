<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import BrandMark from '@/components/BrandMark.vue'
import { useAuthStore } from '@/stores/auth'
import * as authApi from '@/api/auth'

const router = useRouter()
const auth = useAuthStore()

const mode = ref<'login' | 'change'>('login')
const loading = ref(false)
const form = reactive({ username: '', password: '' })
const pwForm = reactive({ oldPassword: '', newPassword: '', confirm: '' })

async function submit() {
  if (!form.username || !form.password) {
    ElMessage.warning('请填写用户名和密码')
    return
  }
  loading.value = true
  try {
    await auth.login(form.username, form.password)
    ElMessage.success('登录成功')
    router.push('/admin')
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '登录失败')
  } finally {
    loading.value = false
  }
}

async function changePassword() {
  if (!pwForm.oldPassword || !pwForm.newPassword) {
    ElMessage.warning('请填写原口令与新口令')
    return
  }
  if (pwForm.newPassword.length < 6) {
    ElMessage.warning('新口令不得少于 6 位')
    return
  }
  if (pwForm.newPassword !== pwForm.confirm) {
    ElMessage.warning('两次输入的新口令不一致')
    return
  }
  loading.value = true
  try {
    const res = await authApi.changePassword(pwForm.oldPassword, pwForm.newPassword)
    ElMessage.success(res.detail || '口令已修改')
    auth.clearLocal()
    mode.value = 'login'
    pwForm.oldPassword = pwForm.newPassword = pwForm.confirm = ''
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '修改失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login">
    <header class="topbar">
      <a class="brand" href="/" @click.prevent="router.push('/')">
        <BrandMark :size="20" />
        <span class="brand-name">医疗安全问答</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-en">MED · SAFETY</span>
      </a>
      <button class="text-link" @click="router.push('/chat')">返回问答</button>
    </header>

    <main class="main">
      <section class="form-card card">
        <h1 class="form-title">{{ mode === 'login' ? '登录后台' : '修改口令' }}</h1>
        <p class="form-sub">
          {{ mode === 'login' ? '使用管理员账号与口令进入。' : '修改后当前登录状态会失效，需重新登录。' }}
        </p>

        <div class="tabs" role="tablist" aria-label="账号操作">
          <button
            class="tab"
            :class="{ on: mode === 'login' }"
            role="tab"
            :aria-selected="mode === 'login'"
            @click="mode = 'login'"
          >登录</button>
          <button
            class="tab"
            :class="{ on: mode === 'change' }"
            role="tab"
            :aria-selected="mode === 'change'"
            @click="mode = 'change'"
          >修改口令</button>
        </div>

        <el-form v-if="mode === 'login'" label-position="top" class="fields" @submit.prevent="submit">
          <el-form-item label="管理员账号">
            <el-input v-model="form.username" placeholder="请输入管理员账号" autocomplete="username" />
          </el-form-item>
          <el-form-item label="口令">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              placeholder="请输入口令"
              autocomplete="current-password"
              @keyup.enter="submit"
            />
          </el-form-item>
          <button class="btn-black submit" type="button" :disabled="loading" @click="submit">
            {{ loading ? '登录中…' : '登录' }}
          </button>
        </el-form>

        <el-form v-else label-position="top" class="fields" @submit.prevent="changePassword">
          <el-form-item label="原口令">
            <el-input v-model="pwForm.oldPassword" type="password" show-password placeholder="请输入当前口令" autocomplete="current-password" />
          </el-form-item>
          <el-form-item label="新口令（至少 6 位）">
            <el-input v-model="pwForm.newPassword" type="password" show-password placeholder="请输入新口令" autocomplete="new-password" />
          </el-form-item>
          <el-form-item label="确认新口令">
            <el-input
              v-model="pwForm.confirm"
              type="password"
              show-password
              placeholder="再次输入新口令"
              autocomplete="new-password"
              @keyup.enter="changePassword"
            />
          </el-form-item>
          <p class="notice">修改口令后当前登录状态会失效，需要重新登录。</p>
          <button class="btn-black submit" type="button" :disabled="loading" @click="changePassword">
            {{ loading ? '提交中…' : '确认修改' }}
          </button>
        </el-form>

        <footer class="form-foot">
          <span>普通用户无需登录</span>
          <button class="link-btn" @click="router.push('/chat')">直接使用问答 →</button>
        </footer>
      </section>
    </main>
  </div>
</template>

<style scoped>
.login {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--canvas);
}

/* ---------- 顶栏 ---------- */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-6);
  height: var(--size-64);
  padding: 0 var(--space-8);
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.text-link {
  appearance: none;
  border: 0;
  background: none;
  padding: 0;
  font-size: var(--text-13);
  color: var(--ink-2);
  cursor: pointer;
  transition: color var(--duration-2) var(--ease-out);
}

.text-link:hover {
  color: var(--ink);
}

/* ---------- 表单 ---------- */
.main {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-12) var(--space-5);
}

.form-card {
  width: 100%;
  max-width: 400px;
  padding: var(--space-8);
}

.form-title {
  font-size: var(--text-20);
  font-weight: 600;
  letter-spacing: -0.01em;
  line-height: 1.3;
}

.form-sub {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  color: var(--ink-2);
  line-height: 1.7;
}

/* 下划线 tabs */
.tabs {
  display: flex;
  gap: var(--space-6);
  margin: var(--space-6) 0 var(--space-5);
  border-bottom: 1px solid var(--line);
}

.tab {
  appearance: none;
  border: 0;
  background: none;
  padding: 0 0 10px;
  margin-bottom: -1px;
  font-size: var(--text-13);
  color: var(--ink-3);
  cursor: pointer;
  border-bottom: 2px solid transparent;
  transition: color var(--duration-2) var(--ease-out),
    border-color var(--duration-2) var(--ease-out);
}

.tab:hover {
  color: var(--ink);
}

.tab.on {
  color: var(--ink);
  font-weight: 600;
  border-bottom-color: var(--ink);
}

.fields :deep(.el-form-item) {
  margin-bottom: var(--space-4);
}

.fields :deep(.el-input__wrapper) {
  height: var(--size-40);
}

.submit {
  width: 100%;
  height: 40px;
  margin-top: var(--space-2);
}

.notice {
  margin-bottom: var(--space-4);
  padding: var(--space-3) var(--space-4);
  border-left: 2px solid var(--warn);
  border-radius: 0 var(--radius-4) var(--radius-4) 0;
  background: var(--warn-soft);
  font-size: var(--text-12);
  line-height: 1.7;
  color: var(--warn);
}

.form-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  margin-top: var(--space-6);
  padding-top: var(--space-4);
  border-top: 1px solid var(--line);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.link-btn {
  appearance: none;
  border: 0;
  background: none;
  padding: 0;
  font-size: var(--text-13);
  color: var(--ink);
  cursor: pointer;
}

.link-btn:hover {
  color: var(--accent);
}

/* ---------- 响应式 ---------- */
@media (max-width: 600px) {
  .topbar {
    height: 56px;
    padding: 0 var(--space-5);
  }
  .brand-en,
  .brand-divider {
    display: none;
  }
  .main {
    align-items: flex-start;
    padding: var(--space-8) var(--space-4);
  }
  .form-card {
    padding: var(--space-5);
  }
  .form-foot {
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-1);
  }
}
</style>
