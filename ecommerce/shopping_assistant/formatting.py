from markdown_it import MarkdownIt


# The model can format prose, but only server-sourced product and account panels create links.
markdown = MarkdownIt('commonmark', {'html': False}).disable(['link', 'image', 'autolink'])


def render_reply(text):
    return markdown.render(text)
