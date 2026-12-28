import { createRouter, createWebHistory } from 'vue-router'
import ErrorPanel from '../components/ErrorPanel.vue'
import Gallery from '../components/Gallery.vue'
import HomeView from '../views/HomeView.vue'
import PostDetailView from '../views/PostDetailView.vue'

// 导入管理员登录页面组件。
import AdminLoginView from '../views/AdminLoginView.vue'
// 导入新建草稿页面。
import AdminDraftView from '../views/AdminDraftView.vue'
// 导入后台文章列表页。
import AdminPostsView from '../views/AdminPostsView.vue'
import AdminTrashView from '../views/AdminTrashView.vue'
const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  // 打开新页面从顶部阅读，浏览器后退时恢复列表位置。
  scrollBehavior(to, _from, savedPosition) {
    if (to.hash === '#search') {
      document.getElementById('search')?.focus()
      return { el: '#search', top: 100 }
    }
    if (savedPosition) return savedPosition
    const heading = to.hash.startsWith('#article-section-')
      ? document.getElementById(to.hash.slice(1))
      : null
    return heading ? { el: heading, top: 80 } : { top: 0 }
  },
  routes: [
    { path: '/admin/categories', component: () => import('../views/CategoriesView.vue') },
    { path: '/admin/operations', component: () => import('../views/OperationsView.vue') },
    { path: '/admin/read/:id', component: PostDetailView, meta: { private: true } },
    { path: '/500', component: ErrorPanel, props: { code: 500 } },
    { path: '/:pathMatch(.*)*', component: ErrorPanel, props: { code: 404 } },
    { path: '/archive', component: () => import('../views/ArchiveView.vue') },
    { path: '/about', component: () => import('../views/AboutView.vue') },
    { path: '/admin', redirect: '/admin/dashboard' },
    { path: '/admin/dashboard', component: () => import('../views/DashboardView.vue') },
    { path: '/admin/profile', component: () => import('../views/SettingsView.vue') },
    { path: '/admin/settings', component: () => import('../views/SettingsView.vue') },
    { path: '/admin/images', component: Gallery },
    { path: '/admin/tags', component: () => import('../views/TagsView.vue') },
    { path: '/admin/backup', component: AdminPostsView, meta: { backup: true } },
    {
      path: '/',
      name: 'home',
      component: HomeView
    },
    {
      path: '/post/:id',
      name: 'post-detail',
      component: PostDetailView
    },
    // 打开 /admin/login 时显示管理员登录页。
    {
      path: '/admin/login',
      component: AdminLoginView
    },
    // 打开这个地址时，显示新建草稿表单。
    {
      path: '/admin/posts/new',
      meta: { editor: true },
      component: AdminDraftView
    },
    // 访问 /admin/posts/:id/edit 时显示草稿编辑页。
    {
      path: '/admin/posts/:id/edit',
      name: 'admin-edit-post',
      meta: { editor: true },
      component: AdminDraftView
    },
    // 回收站集中展示已删除的草稿。
    {
      path: '/admin/trash',
      component: AdminTrashView
    },
    // 打开 /admin/posts 时显示后台文章列表。
    {
      path: '/admin/posts',
      component: AdminPostsView
    }
  ]
})

export default router
