removed {
  from = aws_opensearch_domain.archive_search

  lifecycle {
    destroy = false
  }
}
